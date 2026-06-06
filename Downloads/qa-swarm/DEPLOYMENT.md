# QA Swarm Deployment Guide

This guide covers deploying QA Swarm to Vercel, Docker, and Kubernetes.

---

## 1. Vercel Deployment

### Prerequisites
- Vercel account (https://vercel.com)
- GitHub repository with the code
- Environment variables configured

### Steps

#### 1.1 Create `vercel.json`
```json
{
  "version": 2,
  "builds": [
    {
      "src": "main.py",
      "use": "@vercel/python"
    }
  ],
  "routes": [
    {
      "src": "/(.*)",
      "dest": "main.py"
    }
  ],
  "env": {
    "QA_LLM_PROVIDER": "openrouter",
    "QA_CHAT_MODEL": "meta-llama/llama-3.1-70b-instruct",
    "QA_EMBED_MODEL": "openai/text-embedding-3-small"
  }
}
```

#### 1.2 Environment Variables
Set in Vercel Dashboard (Settings → Environment Variables):
- `QA_OPENROUTER_API_KEY`: Your OpenRouter API key
- `QA_LLM_PROVIDER`: `openrouter`
- `QA_CHAT_MODEL`: `meta-llama/llama-3.1-70b-instruct`
- `QA_EMBED_MODEL`: `openai/text-embedding-3-small`
- `QA_KB_DIR`: `/tmp/kb_store` (temp storage, will reset on redeploy)
- `QA_OUTPUT_DIR`: `/tmp/out` (temp storage)

#### 1.3 Deploy
```bash
npm i -g vercel
vercel login
vercel
```

**Note:** Vercel has limitations:
- Max 12 second execution time (use serverless functions)
- No persistent storage (use external storage like S3)
- Cold starts may cause timeouts

### Better Alternative: Railway/Render
For Python FastAPI apps, consider:
- **Railway.app**: Easier Python deployment
- **Render.com**: Generous free tier
- **Fly.io**: Global deployment

---

## 2. Docker Deployment

### 2.1 Update Dockerfile
```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY . .

# Create directories for persistence
RUN mkdir -p kb_store out

# Expose port
EXPOSE 8080

# Set environment variables
ENV QA_LLM_PROVIDER=openrouter
ENV QA_KB_DIR=/app/kb_store
ENV QA_OUTPUT_DIR=/app/out

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
  CMD curl -f http://localhost:8080/health || exit 1

# Run application
CMD ["python", "main.py"]
```

### 2.2 Build and Run
```bash
# Build
docker build -t qa-swarm:latest -f docker/Dockerfile .

# Run
docker run -d \
  --name qa-swarm \
  -p 8080:8080 \
  -v qa-swarm-kb:/app/kb_store \
  -v qa-swarm-out:/app/out \
  -e QA_LLM_PROVIDER=openrouter \
  -e QA_OPENROUTER_API_KEY=your-key-here \
  qa-swarm:latest

# Check logs
docker logs -f qa-swarm
```

### 2.3 Docker Compose
```yaml
version: '3.8'

services:
  qa-swarm:
    build:
      context: .
      dockerfile: docker/Dockerfile
    ports:
      - "8080:8080"
    environment:
      QA_LLM_PROVIDER: openrouter
      QA_OPENROUTER_API_KEY: ${QA_OPENROUTER_API_KEY}
      QA_KB_DIR: /app/kb_store
      QA_OUTPUT_DIR: /app/out
    volumes:
      - qa-swarm-kb:/app/kb_store
      - qa-swarm-out:/app/out
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8080/health"]
      interval: 30s
      timeout: 10s
      retries: 3

volumes:
  qa-swarm-kb:
  qa-swarm-out:
```

Run with:
```bash
docker-compose up -d
```

---

## 3. Kubernetes Deployment

### 3.1 Kubernetes Manifests

#### deployment.yaml
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: qa-swarm
  labels:
    app: qa-swarm
spec:
  replicas: 2
  selector:
    matchLabels:
      app: qa-swarm
  template:
    metadata:
      labels:
        app: qa-swarm
    spec:
      containers:
      - name: qa-swarm
        image: qa-swarm:latest
        imagePullPolicy: Always
        ports:
        - containerPort: 8080
          name: http
        env:
        - name: QA_LLM_PROVIDER
          value: "openrouter"
        - name: QA_CHAT_MODEL
          value: "meta-llama/llama-3.1-70b-instruct"
        - name: QA_EMBED_MODEL
          value: "openai/text-embedding-3-small"
        - name: QA_KB_DIR
          value: "/data/kb_store"
        - name: QA_OUTPUT_DIR
          value: "/data/out"
        - name: QA_OPENROUTER_API_KEY
          valueFrom:
            secretKeyRef:
              name: qa-swarm-secrets
              key: openrouter-api-key
        resources:
          requests:
            memory: "256Mi"
            cpu: "250m"
          limits:
            memory: "512Mi"
            cpu: "500m"
        livenessProbe:
          httpGet:
            path: /health
            port: 8080
          initialDelaySeconds: 10
          periodSeconds: 30
        readinessProbe:
          httpGet:
            path: /health
            port: 8080
          initialDelaySeconds: 5
          periodSeconds: 10
        volumeMounts:
        - name: data
          mountPath: /data
      volumes:
      - name: data
        persistentVolumeClaim:
          claimName: qa-swarm-pvc
---
apiVersion: v1
kind: Service
metadata:
  name: qa-swarm
  labels:
    app: qa-swarm
spec:
  type: LoadBalancer
  ports:
  - port: 80
    targetPort: 8080
    protocol: TCP
  selector:
    app: qa-swarm
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: qa-swarm-pvc
spec:
  accessModes:
    - ReadWriteOnce
  resources:
    requests:
      storage: 10Gi
---
apiVersion: v1
kind: Secret
metadata:
  name: qa-swarm-secrets
type: Opaque
stringData:
  openrouter-api-key: "your-api-key-here"
```

#### configmap.yaml
```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: qa-swarm-config
data:
  QA_LLM_PROVIDER: "openrouter"
  QA_CHAT_MODEL: "meta-llama/llama-3.1-70b-instruct"
  QA_EMBED_MODEL: "openai/text-embedding-3-small"
  QA_KB_DIR: "/data/kb_store"
  QA_OUTPUT_DIR: "/data/out"
  QA_BATCH_CONCURRENCY: "4"
```

### 3.2 Deploy to Kubernetes

```bash
# Create namespace
kubectl create namespace qa-swarm

# Create secret
kubectl create secret generic qa-swarm-secrets \
  --from-literal=openrouter-api-key=YOUR_API_KEY \
  -n qa-swarm

# Apply manifests
kubectl apply -f deployment.yaml -n qa-swarm
kubectl apply -f configmap.yaml -n qa-swarm

# Check status
kubectl get pods -n qa-swarm
kubectl get svc -n qa-swarm

# Port forward to test
kubectl port-forward svc/qa-swarm 8080:80 -n qa-swarm

# View logs
kubectl logs -f deployment/qa-swarm -n qa-swarm
```

### 3.3 Ingress (for production)
```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: qa-swarm
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt-prod
spec:
  ingressClassName: nginx
  tls:
  - hosts:
    - qa-swarm.example.com
    secretName: qa-swarm-tls
  rules:
  - host: qa-swarm.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            name: qa-swarm
            port:
              number: 80
```

---

## 4. Environment Variables Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `QA_LLM_PROVIDER` | `openrouter` | LLM provider (mock/gemini/openrouter) |
| `QA_CHAT_MODEL` | `meta-llama/llama-3.1-70b-instruct` | Chat model |
| `QA_EMBED_MODEL` | `openai/text-embedding-3-small` | Embedding model |
| `QA_OPENROUTER_API_KEY` | - | **Required** for OpenRouter |
| `QA_KB_DIR` | `kb_store` | Knowledge base storage path |
| `QA_OUTPUT_DIR` | `out` | QA results storage path |
| `QA_BATCH_CONCURRENCY` | `4` | Parallel report processing |
| `QA_MAX_PARALLEL_AGENTS` | `8` | Max concurrent agents |

---

## 5. Production Checklist

- [ ] Use environment secrets for API keys
- [ ] Enable persistent storage for KB and results
- [ ] Set up logging and monitoring
- [ ] Configure health checks
- [ ] Use load balancer for HA
- [ ] Enable rate limiting
- [ ] Use HTTPS/TLS
- [ ] Set resource limits (CPU/Memory)
- [ ] Configure auto-scaling
- [ ] Backup KB and results regularly

---

## 6. Troubleshooting

### Port already in use
```bash
lsof -i :8080
kill -9 <PID>
```

### Out of memory
Increase memory limits in docker-compose or Kubernetes YAML.

### Slow embeddings
Use mock embeddings (free) or switch to faster embed model.

### Rate limit errors
- Add delays between requests
- Use batching
- Upgrade API plan

---

## 7. Cost Estimation

| Deployment | Service | Cost |
|-----------|---------|------|
| **Vercel** | Serverless | $0-20/month |
| **Railway** | Container | $0-50/month |
| **Render** | Container | $7-100/month |
| **Kubernetes** (AWS EKS) | Managed K8s | $73+ (baseline) |
| **Docker Compose** (Self-hosted) | VPS | $5-50/month |

**API Costs (OpenRouter):**
- Claude 3.5 Sonnet: ~$0.003 per 1K input tokens
- Llama 3.1 70B: ~$0.0001 per 1K tokens
- Estimate: $0.01-0.05 per report analyzed

---

## Next Steps

1. Choose deployment platform (recommended: Railway or Render)
2. Set up environment variables
3. Deploy and test
4. Monitor health and performance
5. Set up backup strategy

For questions, refer to platform-specific documentation.
