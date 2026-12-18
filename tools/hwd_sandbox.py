"""Windows-only Stripe sandbox configuration. Never reads or replaces production settings."""
import getpass, os, re, subprocess, sys, tempfile, warnings
from pathlib import Path
import win32crypt

ROOT = Path(__file__).resolve().parents[1]
STORE = Path.home() / ".hwd" / "stripe-sandbox.dpapi"


def valid(value):
    return bool(re.fullmatch(r"(sk|rk)_test_[a-zA-Z0-9]{12,}", value))


def store(value, path=STORE):
    if not valid(value):
        raise ValueError("Only sandbox keys are accepted.")
    if path.parent.resolve() != path.parent or path.is_symlink():
        raise ValueError("Unexpected configuration path.")
    data = win32crypt.CryptProtectData(value.encode(), "HWD sandbox", None, None, None, 0)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


def load(path=STORE):
    if path.exists():
        return win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 0)[1].decode()
    return os.environ.get("STRIPE_TEST_KEY", "")


def main():
    mode = sys.argv[1:] or ["check"]
    if mode == ["configure"]:
        if not sys.stdin.isatty():
            sys.exit("Configure in a private interactive terminal. Do not pass a key as an argument.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            store(getpass.getpass("Stripe sandbox key (hidden): ").strip())
    elif mode not in (["check"], ["run"]):
        sys.exit("Use configure, check or run.")
    key = load()
    if not valid(key):
        sys.exit("No valid Stripe test key configured. No network request made.")
    if mode != ["run"]:
        print("Sandbox credential present. Format checked locally only.")
        return
    env = {k:v for k,v in os.environ.items() if k.upper() in
           {"PATH","SYSTEMROOT","TEMP","TMP","USERPROFILE","LOCALAPPDATA","COMSPEC","PATHEXT"}}
    env["STRIPE_TEST_KEY"] = key
    result = subprocess.run(["node","backend/stripe_testmode.mjs"], cwd=ROOT, env=env,
                            capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    # Never emit raw provider messages, URLs, or process environment.
    summary = re.search(r"([0-9]+) passed, ([0-9]+) failed \(Stripe test mode\)", result.stdout)
    print(summary.group() if summary else "Sandbox verification incomplete. Check test permissions and catalog.")
    sys.exit(result.returncode or (0 if summary and int(summary[1]) > 0 and int(summary[2]) == 0 else 1))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Sandbox configuration or validation failed. No credential displayed.")
