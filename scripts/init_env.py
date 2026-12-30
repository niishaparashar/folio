"""Create or extend .env with private local credentials, without replacing existing values."""
import os
from pathlib import Path
import re
import secrets

ROOT = Path(__file__).resolve().parents[1]
path = ROOT / ".env"
values = {
    "DB_NAME": "foliodb",
    "DB_USER": "foliouser",
    "DB_PASSWORD": secrets.token_urlsafe(48),
    **{name: secrets.token_urlsafe(64) for name in (
        "AUTH_SECRET_KEY", "POST_SECRET_KEY", "COMMENT_SECRET_KEY", "AI_SECRET_KEY",
        "JWT_SIGNING_KEY", "INTERNAL_SERVICE_KEY", "FOLIO_EMAIL_OTP_SECRET",
    )},
    "FOLIO_PORT": "5173",
    "GROQ_API_KEY": "",
    "BREVO_API_KEY": "",
    "BREVO_SENDER_EMAIL": "",
    "BREVO_SENDER_NAME": "Folio",
    "FOLIO_REQUIRE_EMAIL_VERIFICATION": "True",
    "FOLIO_OAUTH_ORIGIN": "http://localhost:5173",
    "GOOGLE_OAUTH_CLIENT_ID": "",
    "GOOGLE_OAUTH_CLIENT_SECRET": "",
    "GITHUB_OAUTH_CLIENT_ID": "",
    "GITHUB_OAUTH_CLIENT_SECRET": "",
}
existing = path.read_text(encoding="utf-8") if path.exists() else ""
existing_keys = set(re.findall(r"^\s*(?:export\s+)?([A-Z_][A-Z_0-9]*)\s*=", existing, re.M))
missing = {name: value for name, value in values.items() if name not in existing_keys}
if missing:
    mode = "a" if path.exists() else "x"
    with open(path, mode, encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as handle:
        if existing and not existing.endswith("\n"):
            handle.write("\n")
        handle.writelines(f"{name}={value}\n" for name, value in missing.items())
    print(f"Added {len(missing)} missing settings to .env. Existing values were preserved.")
else:
    print(".env already contains all setting names; no changes made.")
print("Keep .env private. Set GROQ_API_KEY only if you want AI research.")
print("Configure Brevo to verify new email registrations and reset passwords; configure Google/GitHub to enable OAuth.")
print("Ensure required secret values are nonempty; .env.example is a template, not a runnable file.")
print("If reusing existing PostgreSQL data, set DB_USER/DB_NAME/DB_PASSWORD to its current credentials before starting.")
