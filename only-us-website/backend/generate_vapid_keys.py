import base64
from pathlib import Path

from py_vapid import Vapid


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def main() -> None:
    vapid = Vapid()
    vapid.generate_keys()
    numbers = vapid.public_key.public_numbers()
    raw_public = b"\x04" + numbers.x.to_bytes(32, "big") + numbers.y.to_bytes(32, "big")
    public_key = b64url(raw_public)
    private_path = Path(__file__).with_name("vapid_private.pem")
    public_path = Path(__file__).with_name("vapid_public.txt")
    private_path.write_bytes(vapid.private_pem())
    public_path.write_text(public_key, encoding="utf-8")
    print("已生成后台通知密钥：")
    print(f"LOVE_VAPID_PUBLIC_KEY={public_key}")
    print(f"LOVE_VAPID_PRIVATE_KEY_FILE={private_path}")
    print("请把私钥文件妥善保存，不要公开。")


if __name__ == "__main__":
    main()
