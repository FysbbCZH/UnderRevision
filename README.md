# UnderRevision

UnderRevision 后端使用 FastAPI 和 SQLite 提供论文评审、修改工作流的基础能力。

## 本地运行

项目目前只支持 `local` 运行模式。默认配置位于 `config.yaml`，数据库写入项目的 `.data/underrevision.db`。

```bash
uv sync --dev
uv run python src/main.py
```

可通过环境变量修改本地数据根目录：

```bash
DATA_ROOT=/path/to/runtime-data uv run python src/main.py
```

运行测试：

```bash
uv run pytest -q
```

## Board API

创建 Board：

```bash
curl -X POST http://127.0.0.1:8000/api/v1/boards \
  -H 'Content-Type: application/json' \
  -d '{"board_name":"My Project"}'
```

查询全部 Board：

```bash
curl http://127.0.0.1:8000/api/v1/boards
```

查询单个 Board：

```bash
curl http://127.0.0.1:8000/api/v1/boards/BOARD_ID
```

修改 Board 名称：

```bash
curl -X PATCH http://127.0.0.1:8000/api/v1/boards/BOARD_ID \
  -H 'Content-Type: application/json' \
  -d '{"board_name":"Renamed Project"}'
```

删除空 Board：

```bash
curl -X DELETE http://127.0.0.1:8000/api/v1/boards/BOARD_ID
```
