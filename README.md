# Cursor OpenAI Adapter

API Python chạy trên localhost và gọi model qua Grok Build SDK. Có thể cấu hình ứng dụng dùng OpenAI API hoặc đường dẫn kiểu OpenRouter.

## Chạy trên Windows

Cần Python 3.12 trở lên, `uv` và khóa loại **Cursor** có quyền **Sign in to the Cursor CLI and SDK**. [Tài liệu khóa](https://docs.grok.com/build/agents-window/security/api-keys) · [Grok Build Python SDK](https://docs.grok.com/build/agents-window/sdk/python)

```powershell
cd D:\SourceCode\cursor-openai-adapter
uv sync --locked
uv run --locked --no-env-file python -m cursor_openai_adapter --prompt-key
```

Nhập khóa Cursor ở dấu nhắc ẩn. Khi chạy tự động, truyền khóa qua biến môi trường `CURSOR_API_KEY` và bỏ `--prompt-key`. Khóa được giữ trong tiến trình. Adapter lắng nghe trên `127.0.0.1:8787`.

| Thiết lập client | Giá trị |
| --- | --- |
| Provider | OpenAI-compatible |
| Base URL | `http://127.0.0.1:8787/v1` hoặc `http://127.0.0.1:8787/api/v1` |
| API key của client | `local` nếu chưa đặt `ADAPTER_API_KEY`; nếu đã đặt, dùng giá trị đó |
| Model | ID trả về từ `GET /v1/models` |

`ADAPTER_API_KEY` là khóa riêng cho client gọi adapter. Đặt biến này trước khi khởi động nếu muốn yêu cầu Bearer token ở các route tương thích OpenAI. `CURSOR_MODELS` là danh sách ID phân cách bằng dấu phẩy, dùng để giới hạn model được phục vụ. Khi để trống, `GET /v1/models` lấy danh sách từ Cursor SDK. Dùng `--port`, `--timeout` hoặc `--concurrency` nếu cần thay đổi mặc định.

### Thử một câu hỏi

Ví dụ dưới đây dùng cấu hình localhost mặc định. Khi đã đặt `ADAPTER_API_KEY`, truyền header `Authorization: Bearer ...` ở cả hai lệnh.

```powershell
$models = (Invoke-RestMethod 'http://127.0.0.1:8787/v1/models').data
$models | Select-Object id

$body = @{
    model = $models[0].id
    messages = @(@{ role = 'user'; content = 'Reply with just OK.' })
} | ConvertTo-Json -Depth 6

Invoke-RestMethod 'http://127.0.0.1:8787/v1/chat/completions' `
    -Method Post -ContentType 'application/json' -Body $body
```

## Phạm vi giao thức

- `GET /v1/models`, `GET /v1/models/{id}` và `POST /v1/chat/completions`, kèm alias `/api/v1`.
- Hỗ trợ nhiều lượt tin nhắn văn bản, một lựa chọn mỗi request, SSE và `stream_options.include_usage` khi SDK trả số token. JSON được kiểm tra trước khi gửi. Phản hồi dùng `stop` cũng được đệm trước khi gửi.
- `response_format` hỗ trợ `text`, `json_object` và `json_schema`. Adapter đưa schema vào prompt rồi kiểm tra kết quả. Nếu SDK trả JSON sai schema, API trả lỗi `invalid_response_format`.
- SDK chạy một lượt agent riêng cho mỗi request, trong thư mục tạm, với các công cụ tắt. Model vẫn chạy trên máy chủ Grok Build. SDK nhận hội thoại dưới dạng prompt và chọn cấu hình lấy mẫu theo model. Adapter nhận `temperature` và `top_p` từ client để tương thích và dùng `max_tokens` hoặc `max_completion_tokens` làm gợi ý độ dài.
- Phạm vi hiện tại là văn bản và JSON. API không triển khai function calling, ảnh, âm thanh, embeddings, Responses API hoặc các tùy chọn định tuyến riêng của OpenRouter.

## Kiểm thử

```powershell
uv run --locked --no-env-file python -m pytest -q
uv run --locked --no-env-file ruff check .
```

Bộ test dùng OpenAI Python SDK và backend Cursor giả để kiểm tra định dạng HTTP. Muốn xác minh khóa và model thật, khởi động bằng `--prompt-key` rồi chạy ví dụ ở trên.
