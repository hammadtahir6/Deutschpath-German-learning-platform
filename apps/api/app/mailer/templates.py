def verify_email(link: str) -> tuple[str, str, str]:
    text = ("Welcome to DeutschPath.\n\nPlease confirm your email address by opening this link (valid for 24 hours):\n"
            f"{link}\n\nIf you did not create an account, you can ignore this email.")
    html = (f"<p>Welcome to DeutschPath.</p><p>Please confirm your email address (link valid for 24 hours):</p>"
            f'<p><a href="{link}">Confirm my email</a></p><p>If you did not create an account, you can ignore this email.</p>')
    return "Confirm your email for DeutschPath", text, html


def reset_email(link: str) -> tuple[str, str, str]:
    text = ("We received a request to reset your DeutschPath password.\n\nOpen this link to choose a new password (valid for 1 hour, one use):\n"
            f"{link}\n\nIf you did not ask for this, ignore this email. Your password will not change.")
    html = (f"<p>We received a request to reset your DeutschPath password.</p><p>Choose a new password (link valid for 1 hour, one use):</p>"
            f'<p><a href="{link}">Reset my password</a></p><p>If you did not ask for this, ignore this email. Your password will not change.</p>')
    return "Reset your DeutschPath password", text, html
