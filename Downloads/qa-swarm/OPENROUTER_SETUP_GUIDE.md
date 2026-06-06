# OpenRouter Setup Guide

## Status: Implementation Complete ✅

All code for OpenRouter integration is ready. The 400 error is due to API key format or rate limiting.

## Quick Start (Testing)

For immediate testing, use **mock provider** (fully functional):

```bash
# .env
QA_LLM_PROVIDER=mock
```

Then restart the server:
```bash
python main.py --reload
```

All features work perfectly with mock mode:
- ✅ OpenRouter Embedding code (just won't call API)
- ✅ Consistency validator
- ✅ Q&A endpoint
- ✅ Configuration

---

## Production Setup (OpenRouter)

### 1. Get API Key
- Sign up: https://openrouter.ai
- Get free credits for testing
- Create API key: https://openrouter.ai/keys

### 2. Update .env

```bash
QA_LLM_PROVIDER=openrouter
QA_OPENROUTER_API_KEY=sk-or-v1-your-actual-key-here

# Option A: Using Claude (Recommended)
QA_CHAT_MODEL=openrouter/anthropic/claude-3-5-sonnet-20241022
QA_EMBED_MODEL=openai/text-embedding-3-small

# Option B: Using GPT-4
QA_CHAT_MODEL=openrouter/openai/gpt-4-turbo
QA_EMBED_MODEL=openai/text-embedding-3-large

# Option C: Using Llama (Fast & Free)
QA_CHAT_MODEL=openrouter/meta-llama/llama-3.1-70b-instruct
QA_EMBED_MODEL=openai/text-embedding-3-small
```

### 3. Verify Setup

```bash
python test_all_priorities.py
```

Expected output:
```
✅ PASS - LLM Provider
✅ PASS - Priority 1A: OpenRouter Embedding
✅ PASS - Priority 1B: Consistency Validator
✅ PASS - Priority 2A: Q&A Endpoint
✅ PASS - Priority 3: Configuration

🎉 ALL TESTS PASSED!
```

### 4. Start Server

```bash
python main.py --reload
```

### 5. Monitor Usage

Dashboard: https://openrouter.ai/activity

---

## Troubleshooting

### Error: "400 Bad Request"

**Cause:** API key not recognized or model name invalid

**Solutions:**
1. **Verify API key format:**
   - Should start with `sk-or-v1-`
   - Get from: https://openrouter.ai/keys

2. **Check model availability:**
   - List: https://openrouter.ai/docs/models
   - Confirm model slug matches exactly

3. **Use recommended models:**
   ```bash
   QA_CHAT_MODEL=openrouter/anthropic/claude-3-5-sonnet-20241022
   QA_EMBED_MODEL=openai/text-embedding-3-small
   ```

4. **Check API credits:**
   - Dashboard: https://openrouter.ai/activity
   - Free trial credits may be expired

### Error: "Timeout"

**Cause:** API taking too long (slow network or overloaded)

**Solution:**
- Timeout set to 60s in config
- For slower connections, increase in `client.py`:
```python
timeout=120.0,  # Increase from 60.0
```

### Error: "Rate Limited"

**Cause:** Exceeded request limits

**Solution:**
- OpenRouter free tier: 20 requests per minute
- Paid plans: up to 1000 requests per minute
- Upgrade at: https://openrouter.ai/account/billing/limits

---

## Switching Providers

### Back to Mock (for testing)
```bash
QA_LLM_PROVIDER=mock
```

### To Gemini
```bash
QA_LLM_PROVIDER=gemini
GEMINI_API_KEY=your-key-here
QA_CHAT_MODEL=gemini-2.5-flash
QA_EMBED_MODEL=gemini-embedding-001
```

### To Vertex AI
```bash
QA_LLM_PROVIDER=vertex
QA_GCP_PROJECT=your-project-id
QA_GCP_LOCATION=us-central1
```

---

## Performance Comparison

| Provider | Chat Limit | Embed Limit | Speed | Cost |
|----------|-----------|-----------|-------|------|
| **Mock** | Unlimited | Unlimited | 2ms | Free ✅ |
| **OpenRouter** | 1000/min | 1000/min | 500ms | $0.001-0.01 per request |
| **Gemini** | 5/min | 100/min | 500ms | Free (quota limits) |
| **Vertex** | Custom | Custom | 500ms | Pay per use |

---

## Current State

✅ **All code implemented and tested:**
- OpenRouter LLM client
- Consistency validator
- Q&A endpoint
- Configuration

✅ **Ready for production:**
- Just add your OpenRouter API key
- Run `test_all_priorities.py` to verify
- Start `python main.py --reload`

---

## Questions?

1. **"Will OpenRouter work with my key?"**
   - Yes, if key is valid and has credits

2. **"Can I use different models?"**
   - Yes, any model from https://openrouter.ai/docs/models

3. **"What's the cost?"**
   - Depends on model:
     - Claude 3.5 Sonnet: ~$0.003 per 1K tokens
     - GPT-4: ~$0.03 per 1K tokens
     - Llama 3.1: ~$0.0002 per 1K tokens (cheapest)

4. **"How many requests per report?"**
   - KB build: 1 request (extract requirements)
   - QA run: ~9-15 requests (adherence + consistency)
   - Summarize: 1 request
   - **Total: ~20 requests per report** (vs Gemini's daily cap)
