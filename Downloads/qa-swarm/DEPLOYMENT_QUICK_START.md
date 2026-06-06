# QA Swarm Deployment Quick Start

Choose your deployment method:

## 🐳 Docker (Recommended for Local & Small Scale)

```bash
# Build image
docker build -t qa-swarm:latest .

# Run with docker-compose
docker-compose up -d

# Access: http://localhost:8080
```

**Stop:**
```bash
docker-compose down
```

---

## ☸️ Kubernetes (Production)

```bash
# Update secret with your API key
sed -i 's/your-api-key-here/YOUR_ACTUAL_KEY/g' k8s-deployment.yaml

# Deploy
kubectl apply -f k8s-deployment.yaml

# Check status
kubectl get pods -n qa-swarm
kubectl get svc -n qa-swarm

# Forward port to test locally
kubectl port-forward svc/qa-swarm 8080:80 -n qa-swarm

# Access: http://localhost:8080
```

**Scale up/down:**
```bash
kubectl scale deployment qa-swarm --replicas=5 -n qa-swarm
```

**Delete deployment:**
```bash
kubectl delete namespace qa-swarm
```

---

## 🚀 Vercel (Serverless, Limited)

```bash
# Install Vercel CLI
npm i -g vercel

# Login
vercel login

# Deploy
vercel

# Set environment variables in Vercel Dashboard:
# - QA_OPENROUTER_API_KEY
# - QA_LLM_PROVIDER=openrouter
```

**Note:** Vercel has 12-second timeout limit. Not ideal for long-running QA jobs.

---

## 🚄 Railway.app (Recommended Alternative)

```bash
# Install Railway CLI
npm i -g @railway/cli

# Login
railway login

# Init project
railway init

# Add environment variables
railway variables set QA_OPENROUTER_API_KEY=your-key

# Deploy
railway up

# View logs
railway logs
```

Cost: Free tier + pay-as-you-go ($0.50 per GB-hour)

---

## 📋 Environment Variables

Required:
- `QA_OPENROUTER_API_KEY`: Your OpenRouter API key

Optional:
- `QA_LLM_PROVIDER`: `openrouter` (default)
- `QA_CHAT_MODEL`: `meta-llama/llama-3.1-70b-instruct` (default)
- `QA_EMBED_MODEL`: `openai/text-embedding-3-small` (default)
- `QA_KB_DIR`: `/app/kb_store` (default)
- `QA_OUTPUT_DIR`: `/app/out` (default)

---

## 🔍 Health Check

All deployments support:
```bash
curl http://your-deployment-url/health
```

Response:
```json
{
  "status": "ok",
  "provider": "openrouter",
  "chat_model": "meta-llama/llama-3.1-70b-instruct",
  "kb_built": true,
  "kb_requirements": 15
}
```

---

## 💰 Cost Comparison

| Platform | Setup | Monthly | Notes |
|----------|-------|---------|-------|
| Docker (Self-hosted) | Free | $5-50/month (VPS) | Full control |
| Kubernetes (AWS EKS) | Free | $73+ (baseline) | Production-grade |
| Railway | Free | $5-100/month | Easiest Python |
| Render | Free | $7-100/month | Good for small projects |
| Vercel | Free | $0-20/month | Limited (12s timeout) |

---

## 🐛 Troubleshooting

### Port already in use
```bash
# Docker
docker-compose down

# Kill process on port 8080
lsof -i :8080 | grep LISTEN | awk '{print $2}' | xargs kill -9
```

### API key not working
- Check key is valid: https://openrouter.ai/keys
- Check account has credits: https://openrouter.ai/settings/credits

### Slow responses
- Switch to faster model: `openai/gpt-4-turbo`
- Enable caching in KB
- Use mock embeddings

### Storage issues
- Kubernetes: Increase PVC size in `k8s-deployment.yaml`
- Docker: Increase volume size
- Vercel: Not recommended for persistent storage

---

## 📚 Full Guide

See `DEPLOYMENT.md` for detailed instructions.

## 🆘 Support

- OpenRouter: https://openrouter.ai/docs
- Docker: https://docs.docker.com
- Kubernetes: https://kubernetes.io/docs
- Railway: https://docs.railway.app
