# Triển khai Cursor OpenAI Adapter

Một image Linux phục vụ API và trang quản trị qua FastAPI trên cổng 8787. Gắn volume tại `/data` để giữ DB SQLite qua các lần nâng cấp.

## Chuẩn bị

```sh
docker build -t registry.example.com/cursor-openai-adapter:0.2.0 .
docker push registry.example.com/cursor-openai-adapter:0.2.0
```

Chuẩn bị mật khẩu quản trị ít nhất 16 ký tự và một khóa Fernet cố định. Khóa Fernet có thể sinh bằng `uv run --locked --no-env-file python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Lưu hai giá trị trong hệ thống quản lý bí mật. Image nhận `ADAPTER_ADMIN_PASSWORD` và `ADAPTER_ENCRYPTION_KEY` qua biến môi trường hoặc qua các biến cùng tên có hậu tố `_FILE`.

## Chạy Docker

```sh
docker run -d --name cursor-openai-adapter \
  --env-file /path/to/adapter.env \
  -p 127.0.0.1:8787:8787 \
  -v cursor-adapter-data:/data \
  registry.example.com/cursor-openai-adapter:0.2.0
```

Mở `http://127.0.0.1:8787/admin`, thêm tài khoản Cursor, tạo agent client và cấp khóa riêng.

Để nâng giới hạn toàn adapter lên 100 yêu cầu đồng thời, thêm `ADAPTER_CONCURRENCY=100` vào tệp truyền qua `--env-file` rồi tạo lại container. Nếu truyền `--concurrency` sau tên image, giá trị đó được ưu tiên. Giới hạn của từng tài khoản Cursor và agent client được thiết lập trong dashboard.

## Chạy Kubernetes

Dùng namespace hiện có của agent. Tạo Secret từ các tệp bí mật trên máy quản trị.

```sh
NS=agents
kubectl -n "$NS" create secret generic cursor-adapter-runtime \
  --from-file=admin-password=/path/to/admin-password \
  --from-file=encryption-key=/path/to/encryption-key
```

Lưu ví dụ sau vào `adapter.yaml`, đổi địa chỉ image và nhãn `app: agent-client` theo cụm. PVC cần StorageClass mặc định hoặc một `storageClassName` phù hợp. NetworkPolicy cần CNI hỗ trợ thực thi.

```yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: cursor-adapter-data
spec:
  accessModes: [ReadWriteOnce]
  resources:
    requests:
      storage: 1Gi
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: cursor-openai-adapter
spec:
  replicas: 1
  strategy:
    type: Recreate
  selector:
    matchLabels:
      app: cursor-openai-adapter
  template:
    metadata:
      labels:
        app: cursor-openai-adapter
    spec:
      automountServiceAccountToken: false
      terminationGracePeriodSeconds: 40
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        runAsGroup: 10001
        fsGroup: 10001
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: adapter
          image: registry.example.com/cursor-openai-adapter:0.2.0
          ports:
            - { name: http, containerPort: 8787 }
          env:
            - { name: ADAPTER_ALLOWED_HOSTS, value: cursor-openai-adapter }
            - { name: ADAPTER_ADMIN_PASSWORD_FILE, value: /run/adapter-secrets/admin-password }
            - { name: ADAPTER_ENCRYPTION_KEY_FILE, value: /run/adapter-secrets/encryption-key }
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: [ALL]
          readinessProbe:
            httpGet:
              path: /readyz
              port: http
              httpHeaders: [{ name: Host, value: localhost }]
          livenessProbe:
            httpGet:
              path: /healthz
              port: http
              httpHeaders: [{ name: Host, value: localhost }]
          volumeMounts:
            - { name: data, mountPath: /data }
            - { name: tmp, mountPath: /tmp }
            - { name: credentials, mountPath: /run/adapter-secrets, readOnly: true }
      volumes:
        - name: data
          persistentVolumeClaim:
            claimName: cursor-adapter-data
        - name: tmp
          emptyDir: {}
        - name: credentials
          secret:
            secretName: cursor-adapter-runtime
            defaultMode: 288
---
apiVersion: v1
kind: Service
metadata:
  name: cursor-openai-adapter
spec:
  type: ClusterIP
  selector:
    app: cursor-openai-adapter
  ports:
    - { name: http, port: 8787, targetPort: http }
---
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: cursor-openai-adapter
spec:
  podSelector:
    matchLabels:
      app: cursor-openai-adapter
  policyTypes: [Ingress]
  ingress:
    - from:
        - podSelector:
            matchLabels:
              app: agent-client
      ports:
        - { protocol: TCP, port: 8787 }
```

```sh
kubectl -n "$NS" apply -f adapter.yaml
kubectl -n "$NS" rollout status deployment/cursor-openai-adapter
kubectl -n "$NS" port-forward svc/cursor-openai-adapter 8787:8787
```

Mở dashboard tại `http://127.0.0.1:8787/admin`. Cấp khóa từ dashboard, lưu vào Secret của agent rồi cấu hình base URL `http://cursor-openai-adapter:8787/v1`. Kiểm tra `GET /v1/models` với khóa của agent và xác nhận request thiếu khóa trả `401`. Có thể dùng mTLS của cụm để mã hóa lưu lượng giữa các Pod. Với dashboard phục vụ qua HTTPS, đặt `ADAPTER_SECURE_COOKIE=1`.

## Nâng cấp và khôi phục

- Sao lưu SQLite bằng snapshot nhất quán hoặc SQLite online backup trước khi nâng image. Giữ khóa Fernet gốc để phục hồi. Cập nhật tag trong `adapter.yaml` và áp dụng lại. Một replica có thể gián đoạn ngắn trong rollout.
- Để xoay khóa agent, cấp khóa mới, chuyển agent sang khóa đó rồi thu hồi khóa cũ. Thay khóa Cursor qua dashboard. Đổi mật khẩu quản trị qua Secret rồi khởi động lại tiến trình.
- Để khôi phục, dùng image phù hợp với bản sao lưu, gắn lại volume và cấp đúng khóa Fernet. Kiểm tra `/readyz`, dashboard và một request qua Service.
