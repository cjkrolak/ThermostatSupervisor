"""
Unit tes module for email_notification.py.
"""

# built-in libraries
# built-in imports
import os
import smtplib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# third-party imports

# local imports
# local libraries
from src import email_notification as eml
from src import environment as env
from src import utilities as util
from tests import unit_test_common as utc


class Test(utc.UnitTest):
    """Test email_notification.py functions."""

    to_address = None
    from_address = None
    from_password = None

    def test_check_email_env_variables(self):
        """
        Verify all required email email env variables are present for tests.

        If this test fails during AzDO CI, check repository secrets stored
        in Azure DevOps variables and also check yml file.
        If this test fails during manual run check env variables in
        local PC environment variables.
        """
        # make sure email account environmental variables are present
        for env_key in ["GMAIL_USERNAME", "GMAIL_PASSWORD"]:
            try:
                print(f"checking for environment variable key {env_key}")
                _ = os.environ[env_key]
                print(f"environment variable key {env_key} was found (PASS)")
            except KeyError:
                fail_msg = f"{env_key} environment variable missing from environment"
                self.fail(fail_msg)

    @mock.patch.dict(
        os.environ, {"GMAIL_USERNAME": "test@gmail.com", "GMAIL_PASSWORD": "testpass"}
    )
    def test_send_email_alerts(self):
        """Test send_email_alerts() functionality."""

        # send message with no inputs, UTIL.NO_ERROR expected
        body = "this is a test of the email notification alert."
        with mock.patch("smtplib.SMTP_SSL") as mock_smtp:
            return_status, return_status_msg = eml.send_email_alert(
                subject="test email alert (no inputs)", body=body
            )
        mock_smtp.assert_not_called()

        fail_msg = (
            f"send email with defaults failed for status code: "
            f"{return_status}: {return_status_msg}"
        )
        self.assertEqual(return_status, util.NO_ERROR, fail_msg)

        # send message with bad port, UTIL.CONNECTION_ERROR expected
        body = (
            "this is a test of the email notification alert with bad "
            "SMTP port input, should fail."
        )
        # Mock SMTP_SSL to raise an OSError for bad port
        with mock.patch("smtplib.SMTP_SSL", side_effect=OSError("Connection refused")):
            with mock.patch.object(util, "unit_test_mode", False), mock.patch.object(
                util, "log_msg"
            ) as mock_log:
                return_status, return_status_msg = eml.send_email_alert(
                    to_address="test@example.invalid",
                    from_address="test@example.invalid",
                    from_password="testpass",
                    server_port=13,
                    subject="test email alert (bad port)",
                    body=body,
                )
        mock_log.assert_any_call(
            "exception during smtp connection: Connection refused",
            mode=util.BOTH_LOG,
            func_name=1,
        )
        fail_msg = (
            f"send email with bad server port failed for status code: "
            f"{return_status}: {return_status_msg}"
        )
        self.assertEqual(return_status, util.CONNECTION_ERROR, fail_msg)

        # send message with bad email address,
        # util.AUTHORIZATION_ERROR expected
        body = (
            "this is a test of the email notification alert with bad "
            "sender email address, should fail."
        )
        # Mock SMTP_SSL and login to raise an SMTPAuthenticationError
        mock_server = mock.Mock()
        mock_server.login.side_effect = smtplib.SMTPAuthenticationError(
            535, "Authentication failed"
        )
        with mock.patch("smtplib.SMTP_SSL", return_value=mock_server):
            with mock.patch.object(util, "unit_test_mode", False), mock.patch.object(
                util, "log_msg"
            ) as mock_log:
                return_status, return_status_msg = eml.send_email_alert(
                    to_address="test@example.invalid",
                    from_address="test@example.invalid",
                    from_password="testpass",
                    subject="test email alert (bad auth)",
                    body=body,
                )
        self.assertTrue(
            any(
                "SMTPAuthenticationError" in call.args[0]
                and call.kwargs == {"mode": util.BOTH_LOG, "func_name": 1}
                for call in mock_log.call_args_list
            )
        )
        mock_log.assert_any_call(
            "exception during email account authorization for "
            "account test@example.invalid: (535, 'Authentication failed')",
            mode=util.BOTH_LOG,
            func_name=1,
        )
        mock_server.login.assert_called_once_with("test@example.invalid", "testpass")
        mock_server.close.assert_called_once()

        fail_msg = (
            f"send email with bad from address failed for status "
            f"code: {return_status}: {return_status_msg}"
        )
        self.assertEqual(return_status, util.AUTHORIZATION_ERROR, fail_msg)

    @mock.patch.dict(
        os.environ, {"GMAIL_USERNAME": "test@gmail.com", "GMAIL_PASSWORD": "testpass"}
    )
    def test_send_email_alert_no_env_key(self):
        """Test send_email_alerts() functionality without email address."""

        # send message with no inputs, UTIL.NO_ERROR expected
        for name_to_omit in ["GMAIL_USERNAME", "GMAIL_PASSWORD"]:
            # to and from address currently share the same env key so add
            # runs with a valid to_address to confirm branch coverage of
            # a missing from address.
            for to_address in [None, "recipient@example.invalid"]:
                valid_msg = ["valid", "invalid"][bool(to_address is None)]
                print(
                    f"testing send_email_alert() with env key "
                    f"{name_to_omit} missing and {valid_msg} to_address..."
                )
                modified_environ = utc.omit_env_vars(name_to_omit)

                body = (
                    f"this is a test of the email notification alert with "
                    f"env var {name_to_omit} omitted."
                )

                # Temporarily disable unit_test_mode to test environment error
                # conditions
                with mock.patch.object(util, "unit_test_mode", False):
                    # Isolate both process and site credentials.
                    with tempfile.TemporaryDirectory() as directory, mock.patch.dict(
                        os.environ, modified_environ, clear=True
                    ), mock.patch.object(
                        env.site_settings,
                        "DEFAULT_SITE_SETTINGS_PATH",
                        Path(directory) / "site.ini",
                    ), mock.patch.object(
                        util, "log_msg"
                    ) as mock_log:
                        return_status, return_status_msg = eml.send_email_alert(
                            to_address=to_address,
                            subject=f"test email alert with "
                            f"env key {name_to_omit} missing",
                            body=body,
                        )
                    mock_log.assert_any_call(
                        f"FATAL ERROR: required environment variable "
                        f"'{name_to_omit}' is missing.",
                        mode=util.STDOUT_LOG + util.DATA_LOG,
                    )

                    fail_msg = (
                        f"send email with no email env key failed for "
                        f"status code: {return_status}: "
                        f"{return_status_msg}"
                    )
                    self.assertEqual(return_status, util.ENVIRONMENT_ERROR, fail_msg)

    @mock.patch.dict(
        os.environ, {"GMAIL_USERNAME": "test@gmail.com", "GMAIL_PASSWORD": "testpass"}
    )
    def test_send_email_alert_smtp_exceptions(self):
        """
        Test send_email_alerts() functionality with mocked exceptions.

        Mail will not be sent due to exception.  Code will continue.
        """
        bogus_exception_code = 99
        bogus_sender = "bogus sender"
        sendmail_exceptions = [
            (smtplib.SMTPHeloError, [bogus_exception_code, "mock SMTPHeloError"]),
            (smtplib.SMTPRecipientsRefused, ["mock SMTPRecipientsRefused"]),
            (
                smtplib.SMTPSenderRefused,
                [bogus_exception_code, "mock SMTPSenderRefused", bogus_sender],
            ),
            (smtplib.SMTPDataError, [bogus_exception_code, "mock SMTPDataError"]),
            (smtplib.SMTPNotSupportedError, ["mock SMTPNotSupportedError"]),
        ]
        for exception, exception_args in sendmail_exceptions:
            print(f"testing mocked '{str(exception)} exception...")

            # mock the exception case
            # Capture loop variables as default args to avoid late binding
            side_effect = lambda *_, exc=exception, args=exception_args, **__: (
                utc.mock_exception(exc, args)
            )

            # Mock SMTP_SSL and setup to reach the sendmail logic
            mock_server = mock.Mock()
            mock_server.sendmail.side_effect = side_effect

            with mock.patch("smtplib.SMTP_SSL", return_value=mock_server):
                # send message with no inputs, UTIL.NO_ERROR expected
                body = (
                    "this is a test of the email notification alert for exception "
                    f"type {str(exception)}."
                )
                # Disable unit test mode to test SMTP exceptions
                with mock.patch.object(
                    util, "unit_test_mode", False
                ), mock.patch.object(util, "log_msg") as mock_log:
                    return_status, return_status_msg = eml.send_email_alert(
                        to_address="test@example.invalid",
                        from_address="test@example.invalid",
                        from_password="testpass",
                        subject=f"test email alert (mocked {str(exception)} exception)",
                        body=body,
                    )
                self.assertTrue(
                    any(
                        "exception during mail send:" in call.args[0]
                        for call in mock_log.call_args_list
                    )
                )
                mock_server.close.assert_called_once()
                fail_msg = (
                    f"send email with mocked SMTP exception returned "
                    f"status code: {return_status}: "
                    f"{return_status_msg}"
                )
                self.assertEqual(return_status, util.EMAIL_SEND_ERROR, fail_msg)


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
