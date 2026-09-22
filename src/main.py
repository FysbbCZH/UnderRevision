"""UnderRevision 后端启动入口。"""

import uvicorn

from underrevision.app import create_app


app = create_app()


def main() -> None:
    """使用 Uvicorn 启动本地开发服务。"""

    uvicorn.run(app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
