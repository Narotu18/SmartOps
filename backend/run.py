import os

import uvicorn

from app.core.env import load_project_env

load_project_env()


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"请在项目根目录 .env 配置 {name}")
    return value


def main() -> None:
    host = _required("SMARTOPS_HOST")
    raw_port = _required("SMARTOPS_PORT")
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise SystemExit("SMARTOPS_PORT 必须为整数") from exc
    if not 1 <= port <= 65535:
        raise SystemExit("SMARTOPS_PORT 必须在 1–65535 之间")
    uvicorn.run("app.main:app", host=host, port=port)


if __name__ == "__main__":
    main()
