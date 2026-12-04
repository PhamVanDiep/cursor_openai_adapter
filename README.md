# Cursor OpenAI Adapter

Dịch vụ FastAPI chạy Cursor SDK qua API tương thích OpenAI. Trang quản trị React dùng shadcn/ui và Tailwind CSS để quản lý tài khoản Cursor, agent client, khóa truy cập và lịch sử vận hành.

## Chạy trên Windows

Cần Python 3.12 trở lên, `uv` và Node.js 24 để build trang quản trị.

```powershell
uv sync --locked
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
uv run --locked --no-env-file python -m cursor_openai_adapter --prompt-admin
```

Nhập mật khẩu quản trị ít nhất 16 ký tự rồi mở `http://127.0.0.1:8787/admin`. Thêm tài khoản Cursor, gán tài khoản cho agent client và cấp khóa. Khóa client chỉ hiển thị một lần và xác thực cả `/v1` lẫn `/api/v1`. Windows Credential Manager bảo vệ khóa mã hóa SQLite mặc định. Dùng `--db` để chọn đường dẫn DB.

Khi chuyển từ bản cũ, truyền `CURSOR_API_KEY` và `ADAPTER_API_KEY` để nhập tài khoản và client mặc định một lần. Có thể dùng `--prompt-key` để nhập khóa Cursor qua dấu nhắc ẩn. `CURSOR_MODELS` cung cấp danh sách model phân cách bằng dấu phẩy cho cấu hình cũ. `--port`, `--timeout` và `--concurrency` điều chỉnh runtime.

Đặt `$env:ADAPTER_CONCURRENCY = '100'` trước khi chạy để cho phép tối đa 100 yêu cầu đồng thời trên toàn adapter. Tham số `--concurrency` được ưu tiên hơn biến môi trường. Giới hạn mặc định là 2.

## Gọi API

| Thiết lập | Giá trị |
| --- | --- |
| Provider | OpenAI-compatible |
| Base URL | `http://127.0.0.1:8787/v1` hoặc `http://127.0.0.1:8787/api/v1` |
| API key | Khóa của agent client, cấp từ dashboard |
| Model | ID được trả về từ `GET /v1/models` |

```powershell
$headers = @{ Authorization = "Bearer $env:AGENT_ADAPTER_API_KEY" }
$base = 'http://127.0.0.1:8787/v1'
$models = (Invoke-RestMethod "$base/models" -Headers $headers).data
$body = @{
    model = $models[0].id
    messages = @(@{ role = 'user'; content = 'Reply with just OK.' })
} | ConvertTo-Json -Depth 6
Invoke-RestMethod "$base/chat/completions" -Headers $headers -Method Post -ContentType 'application/json' -Body $body
```

Hỗ trợ chat văn bản, SSE, `stream_options.include_usage` khi SDK cung cấp token, `stop` và `response_format` gồm `text`, `json_object` và `json_schema`. Adapter chạy một SDK agent văn bản riêng cho mỗi request, với danh sách công cụ rỗng. Phạm vi API là Chat Completions và danh sách model. [Tài liệu Python SDK](https://docs.grok.com/build/agents-window/sdk/python)

## Kiểm thử

```powershell
uv run --locked --no-env-file python -m pytest -q
uv run --locked --no-env-file ruff check .
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend exec -- playwright install chromium
npm.cmd --prefix frontend run test:e2e
```

Playwright chạy trình duyệt thật với dashboard đã build, FastAPI thật và Cursor backend giả. Xem [hướng dẫn triển khai](DEPLOY.md) để chạy bằng image hoặc trên Kubernetes.
