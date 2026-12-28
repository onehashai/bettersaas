import quopri
from functools import cached_property
from urllib.parse import parse_qs, urlparse

import frappe
import requests
from frappe import safe_encode
from frappe.email.doctype.email_queue.email_queue import EmailQueue
from frappe.email.doctype.email_queue.email_queue import SendMailContext as FrappeSendMailContext
from frappe.email.email_body import add_attachment
from frappe.email.smtp import SMTPServer
from frappe.utils import get_hook_method, get_url
from frappe.utils.verified_command import get_signed_params


class SendMailContext(FrappeSendMailContext):
    def get_tracker_url(self, recipient_email):
        params = {
            "recipient_email": recipient_email,
            "reference_name": self.queue_doc.reference_name,
            "reference_doctype": self.queue_doc.reference_doctype,
        }
        if tracker_url := self.queue_doc.get("email_read_tracker_url"):
            return get_url(f"{tracker_url}?{get_signed_params(params)}")

        if self.email_account_doc and self.email_account_doc.track_email_status and self.queue_doc.communication:
            params["communication_name"] = self.queue_doc.communication
            method = "frappe.core.doctype.communication.email.mark_email_as_seen"
            return get_url(f"/api/method/{method}?{get_signed_params(params)}")
        return ""

    def get_tracker_str(self, recipient_email):
        # Older v15 also calls this directly, without a separate URL hook.
        tracker_url = self.get_tracker_url(recipient_email)
        return quopri.encodestring(f'<img src="{tracker_url}"/>'.encode()).decode() if tracker_url else ""

    @cached_property
    def attachments(self):
        attachments = []
        for attachment in self.queue_doc.attachments_list:
            if attachment.get("fcontent"):
                continue

            if attachment.get("fid"):
                file = frappe.get_doc("File", attachment["fid"])
            elif attachment.get("file_url"):
                file = frappe.get_doc("File", {"file_url": attachment["file_url"]})
            elif attachment.get("print_format_attachment") == 1:
                print_args = {key: value for key, value in attachment.items() if key != "print_format_attachment"}
                printed = frappe.attach_print(**print_args)
                self._store_file(printed["fname"], printed["fcontent"])
                attachments.append(printed)
                continue
            else:
                continue

            file_args = {key: value for key, value in attachment.items() if key not in ("fid", "file_url")}
            file_args.update(fname=file.file_name, fcontent=self.get_attachment_content(file))
            attachments.append(file_args)
        return attachments

    def get_attachment_content(self, file):
        if not file.file_url.startswith(("http://", "https://")):
            return file.get_content()

        url = file.file_url
        if "frappe_s3_attachment.controller.generate_file" in url:
            query = parse_qs(urlparse(url).query)
            endpoint = get_url("/api/method/frappe_s3_attachment.controller.generate_signed_url")
            response = requests.get(
                endpoint,
                params={"key": query.get("key", [None])[0], "file_name": query.get("file_name", [None])[0]},
                timeout=30,
            )
            response.raise_for_status()
            url = response.json().get("message")
            if not url:
                frappe.throw(frappe._("Could not get a signed URL for the email attachment."))

        with requests.get(url, stream=True, timeout=30) as response:
            response.raise_for_status()
            return response.content

    def include_attachments(self, message, recipient_email=None):
        if hasattr(FrappeSendMailContext, "attachments"):
            return super().include_attachments(message, recipient_email)

        # Older v15 has no overridable attachment collection.
        message_obj = self.get_message_object(message)
        for attachment in self.attachments:
            add_attachment(**attachment, parent=message_obj)
        return safe_encode(message_obj.as_string())


class EmailQueueOverride(EmailQueue):
    def send(self, smtp_server_instance: SMTPServer = None, force_send: bool = False):
        """Send emails to recipients."""
        if not self.can_send_now() and not force_send:
            return

        with SendMailContext(self, smtp_server_instance) as ctx:
            ctx.fetch_smtp_server()
            message = None
            for recipient in self.recipients:
                if recipient.is_mail_sent():
                    continue

                message = ctx.build_message(recipient.recipient)
                if method := get_hook_method("override_email_send"):
                    method(self, self.sender, recipient.recipient, message)
                else:
                    if not frappe.flags.in_test or frappe.flags.testing_email:
                        ctx.smtp_server.session.sendmail(
                            from_addr=self.sender,
                            to_addrs=recipient.recipient,
                            msg=message.decode("utf-8").encode(),
                        )

                ctx.update_recipient_status_to_sent(recipient)

            if frappe.flags.in_test and not frappe.flags.testing_email:
                frappe.flags.sent_mail = message
                return

            if ctx.email_account_doc.append_emails_to_sent_folder:
                ctx.email_account_doc.append_email_to_sent_folder(message)
