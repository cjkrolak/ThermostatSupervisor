"""
Email notifications from gmail client.

dependencies:
  environment variables must be setup:
  'GMAIL_USERNAME':  from address on gmail service
  'GMAIL_PASSWORD':  GMAIL_USERNAME password
"""

# built-in libraries
# built-in imports
import smtplib
import socket
import sys
import traceback
from email.mime.text import MIMEText

# third-party imports

# local imports
# local libraries
from src import environment as env
from src import utilities as util

# tracing data
module_name = sys.modules[__name__]
host_name = socket.gethostname()
host_ip = socket.gethostbyname(host_name)
email_trace = (
    f"email sent from module '{module_name}' running on {host_name} ({host_ip})"
)


def send_email_alert(
    to_address=None,
    from_address=None,
    from_password=None,
    server_url="smtp.gmail.com",
    server_port=465,
    subject="",
    body="",
):
    """
    Send an email alert on gmail.

    Email alerts are warnings so all exceptions within this module are caught
    and a status code is returned for the caller to disposition.

    inputs:
        to_address(list): list of email addresses
        from_address(str):  from gmail address
        from_password(str): password for from gmail address
        server_url(str): SMTP server URL
        server_port(int): SMTP server port number
        subject(str):  email subject text
        body(str):     email body text
    returns:
        tuple(status(int), msg(str)):  status or error code, 0 for no error
                                       and descriptive explanation.
    """
    return_status_msg_dict = {
        util.NO_ERROR: "no error",
        util.CONNECTION_ERROR: ("connection error, verify SMTP address and port"),
        util.AUTHORIZATION_ERROR: ("authorization error, verify username and password"),
        util.EMAIL_SEND_ERROR: (
            "email send error, verify SMTP protocol "
            "is supported by the sending and "
            "receiving addresses"
        ),
        util.ENVIRONMENT_ERROR: (
            "failed to retrieve email credentials from environment variable"
        ),
    }

    # Skip email sending during unit tests to avoid environment variable errors
    if util.unit_test_mode:
        util.log_msg(
            f"Unit test mode: Skipping email send - Subject: {subject}",
            mode=util.DEBUG_LOG + util.STDOUT_LOG,
            func_name=1,
        )
        return (util.NO_ERROR, return_status_msg_dict[util.NO_ERROR])

    # default email addresses from env variables
    if not to_address:
        buff = env.get_env_variable("GMAIL_USERNAME")
        to_address = buff["value"]
        if buff["status"] != util.NO_ERROR:
            return (buff["status"], return_status_msg_dict[buff["status"]])
    if not from_address:
        buff = env.get_env_variable("GMAIL_USERNAME")
        from_address = buff["value"]
        if buff["status"] != util.NO_ERROR:
            return (buff["status"], return_status_msg_dict[buff["status"]])
    if not from_password:
        buff = env.get_env_variable("GMAIL_PASSWORD")
        from_password = buff["value"]
        if buff["status"] != util.NO_ERROR:
            return (buff["status"], return_status_msg_dict[buff["status"]])

    status = util.NO_ERROR  # default

    # add trace
    body += f"\n\n{email_trace}"

    # build email message
    msg = MIMEText(body)
    msg["Subject"] = ["", "(unittest) "][util.unit_test_mode] + subject
    msg["From"] = from_address
    msg["To"] = to_address

    util.log_msg(
        f"message text={msg.as_string()}",
        mode=util.DEBUG_LOG + util.STDOUT_LOG,
        func_name=1,
    )

    # Skip actual email sending during unit tests after all validation is complete
    if util.unit_test_mode:
        util.log_msg(
            f"Unit test mode: Skipping email send - Subject: {subject}",
            mode=util.DEBUG_LOG + util.STDOUT_LOG,
            func_name=1,
        )
        return (util.NO_ERROR, return_status_msg_dict[util.NO_ERROR])

    try:
        server = smtplib.SMTP_SSL(server_url, server_port)
        util.log_msg(
            "smtp connection successful",
            mode=util.DEBUG_LOG + util.STDOUT_LOG,
            func_name=1,
        )
    except (
        ValueError,  # not sure if this exception will be raised here
        OSError,  # on AzDO with bad port, also catches TimeoutError
    ) as ex:
        util.log_msg(
            f"exception during smtp connection: {str(ex)}",
            mode=util.BOTH_LOG,
            func_name=1,
        )
        return (util.CONNECTION_ERROR, return_status_msg_dict[status])
    server.ehlo()
    try:
        server.login(from_address, from_password)
        util.log_msg(
            f"email account authorization for account {from_address} successful",
            mode=util.DEBUG_LOG + util.STDOUT_LOG,
            func_name=1,
        )
    except (
        smtplib.SMTPHeloError,
        smtplib.SMTPAuthenticationError,
        smtplib.SMTPNotSupportedError,
        smtplib.SMTPException,
    ) as ex:
        util.log_msg(traceback.format_exc(), mode=util.BOTH_LOG, func_name=1)
        util.log_msg(
            "exception during email account authorization for "
            f"account {from_address}: {str(ex)}",
            mode=util.BOTH_LOG,
            func_name=1,
        )
        server.close()
        return (util.AUTHORIZATION_ERROR, return_status_msg_dict[status])
    try:
        server.sendmail(from_address, to_address, msg.as_string())
        util.log_msg(
            "mail send was successful",
            mode=util.DEBUG_LOG + util.STDOUT_LOG,
            func_name=1,
        )
    except (
        smtplib.SMTPHeloError,
        smtplib.SMTPRecipientsRefused,
        smtplib.SMTPSenderRefused,
        smtplib.SMTPDataError,
        smtplib.SMTPNotSupportedError,
    ) as ex:
        util.log_msg(
            f"exception during mail send: {str(ex)}", mode=util.BOTH_LOG, func_name=1
        )
        server.close()
        return (util.EMAIL_SEND_ERROR, return_status_msg_dict[status])
    server.close()
    util.log_msg("Email sent!", mode=util.DEBUG_LOG + util.STDOUT_LOG, func_name=1)

    return (status, return_status_msg_dict[status])


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    send_email_alert(
        subject="test email alert",
        body="this is a test of the email notification alert.",
    )
