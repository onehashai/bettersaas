import frappe
import subprocess
import os
from frappe.utils import get_bench_path

IGNORE_IP_FILE = os.path.join(get_bench_path(), "ignoreips.list")


def run_ignoreip(action, ip):
    # Root-owned helper, the only command the bench user may run through sudo without a password.
    subprocess.run(
        ["sudo", "-n", "/usr/local/sbin/fail2ban-ignoreip", action, str(ip)], check=True
    )


def get_current_ignore_ips():
    if not os.path.exists(IGNORE_IP_FILE):
        return []
    try:
        with open(IGNORE_IP_FILE, "r") as f:
            return list(filter(None, f.read().strip().splitlines()))
    except Exception as e:
        frappe.log_error("Failed to read ignoreips file", e)
        return []


def update_ignoreip_file(ip_list):
    try:
        unique_ips = sorted(set(ip_list))
        with open(IGNORE_IP_FILE, "w") as f:
            f.write("\n".join(unique_ips) + "\n")
    except Exception as e:
        frappe.log_error("Error updating ignoreips file", e)


def set_ignore_ips(ip_list):
    if not ip_list:
        return

    for ip in ip_list:
        try:
            run_ignoreip("add", ip)
        except Exception as e:
            frappe.log_error("Error occurred while addignoreip", e)

    current_ips = get_current_ignore_ips()
    new_ips = sorted(set(current_ips + ip_list))
    update_ignoreip_file(new_ips)


def remove_ignore_ips(ip_list):
    if not ip_list:
        return

    for ip in ip_list:
        try:
            run_ignoreip("del", ip)
        except Exception as e:
            frappe.log_error("Error occurred while delignoreip", e)

    current_ips = get_current_ignore_ips()
    remaining_ips = sorted(set(current_ips) - set(ip_list))
    update_ignoreip_file(remaining_ips)


def reapply_ignore_ips_from_file():
    ip_list = get_current_ignore_ips()
    set_ignore_ips(ip_list)
