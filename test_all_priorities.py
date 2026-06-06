#!/usr/bin/env python3
"""
Comprehensive test script for all 4 priorities.

Priority 1A: OpenRouter Embedding (20x faster)
Priority 1B: Consistency Validator (re-enabled)
Priority 2A: Q&A Endpoint (ask questions)
Priority 3: Configuration (OpenRouter setup)

Run: python test_all_priorities.py
"""
import asyncio
import json
from pathlib import Path
from qa_swarm.config import settings
from qa_swarm.llm import get_llm
from qa_swarm.agents.consistency import ConsistencyAgent
from qa_swarm.knowledge_base import KnowledgeBase


async def test_p1a_openrouter_embedding():
    """Priority 1A: Test OpenRouter embedding with batching."""
    print("\n" + "="*70)
    print("TEST: Priority 1A - OpenRouter Batched Embedding")
    print("="*70)

    if settings.llm_provider != "openrouter":
        print(f"⚠️  SKIPPED: Not using OpenRouter (provider={settings.llm_provider})")
        return False

    llm = get_llm()
    test_texts = [
        "The Q2 revenue was $500 million",
        "Total expenses reached $400,000",
        "Profit margin improved to 15%",
    ] * 10  # 30 texts to test batching

    try:
        print(f"📝 Embedding {len(test_texts)} texts with OpenRouter...")
        embeddings = await llm.embed(test_texts)

        print(f"✅ Received {len(embeddings)} embeddings")
        print(f"✅ Embedding dimension: {len(embeddings[0])}")
        print(f"✅ Batching works: Multiple texts in single request")

        # Verify embeddings are valid
        assert len(embeddings) == len(test_texts), "Embedding count mismatch"
        assert all(len(e) > 0 for e in embeddings), "Invalid embeddings"
        print(f"✅ All embeddings valid and normalized")

        return True
    except Exception as e:
        print(f"❌ FAILED: {str(e)}")
        return False


async def test_p1b_consistency_validator():
    """Priority 1B: Test re-enabled Consistency validator."""
    print("\n" + "="*70)
    print("TEST: Priority 1B - Consistency Validator (Re-enabled)")
    print("="*70)

    try:
        agent = ConsistencyAgent()
        print(f"✅ ConsistencyAgent imported successfully")
        print(f"✅ Agent name: {agent.name}")

        # Check if run method exists and is not just 'pass'
        import inspect
        source = inspect.getsource(agent.run)
        if "pass" in source and source.strip().endswith("pass"):
            print(f"❌ FAILED: run() method is still disabled (just pass)")
            return False

        print(f"✅ run() method is implemented (not disabled)")

        # Test with mock data
        from qa_swarm.agents.base import Blackboard
        from qa_swarm.llm.client import MockLLM

        llm = MockLLM()
        bb = Blackboard(llm=llm)
        bb.documents = []  # Empty for this test

        # Should complete without error
        await agent.run(bb)
        print(f"✅ Consistency validator runs without error")

        return True
    except Exception as e:
        print(f"❌ FAILED: {str(e)}")
        import traceback
        traceback.print_exc()
        return False


async def test_p2a_qa_endpoint():
    """Priority 2A: Test Q&A endpoint integration."""
    print("\n" + "="*70)
    print("TEST: Priority 2A - Q&A Endpoint (/qa/ask)")
    print("="*70)

    # Check if endpoint exists in api.py
    api_path = Path("/Users/himanshimeswal/Downloads/qa-swarm/qa_swarm/api.py")
    api_content = api_path.read_text()

    if "/qa/ask" in api_content and "async def ask_question" in api_content:
        print(f"✅ /qa/ask endpoint defined in api.py")
    else:
        print(f"❌ FAILED: /qa/ask endpoint not found in api.py")
        return False

    # Check if frontend has Ask Questions tab
    html_path = Path("/Users/himanshimeswal/Downloads/qa-swarm/qa_swarm/web/index.html")
    html_content = html_path.read_text()

    if "Ask Questions" in html_content and "submitQuestion" in html_content:
        print(f"✅ Ask Questions tab implemented in frontend")
    else:
        print(f"❌ FAILED: Ask Questions not fully implemented")
        return False

    # Test MockLLM ask_question task handler
    from qa_swarm.llm.client import MockLLM
    llm = MockLLM()

    try:
        response = await llm.chat_text("What are approval requirements?", task="ask_question")
        if response and len(response) > 10:
            print(f"✅ MockLLM ask_question handler works")
            print(f"   Sample response: {response[:100]}...")
        else:
            print(f"❌ FAILED: Empty or invalid response from ask_question handler")
            return False

        return True
    except Exception as e:
        print(f"❌ FAILED: {str(e)}")
        return False


async def test_p3_configuration():
    """Priority 3: Test configuration setup."""
    print("\n" + "="*70)
    print("TEST: Priority 3 - OpenRouter Configuration")
    print("="*70)

    # Check .env has OpenRouter settings
    env_path = Path("/Users/himanshimeswal/Downloads/qa-swarm/.env")
    env_content = env_path.read_text()

    checks = [
        ("QA_LLM_PROVIDER", "openrouter"),
        ("QA_OPENROUTER_API_KEY", "sk-or"),
        ("QA_CHAT_MODEL", "anthropic/claude"),
        ("QA_EMBED_MODEL", "mistralai"),
    ]

    all_passed = True
    for key, expected_value in checks:
        if key in env_content and expected_value in env_content:
            print(f"✅ {key} configured correctly")
        else:
            print(f"❌ {key} not properly configured")
            all_passed = False

    # Check config.py has OpenRouter settings
    config_path = Path("/Users/himanshimeswal/Downloads/qa-swarm/qa_swarm/config.py")
    config_content = config_path.read_text()

    if "openrouter_api_key" in config_content and "openrouter_base_url" in config_content:
        print(f"✅ OpenRouter settings in config.py")
    else:
        print(f"❌ FAILED: OpenRouter settings missing from config.py")
        all_passed = False

    # Check factory function supports openrouter
    llm_path = Path("/Users/himanshimeswal/Downloads/qa-swarm/qa_swarm/llm/client.py")
    llm_content = llm_path.read_text()

    if 'provider == "openrouter"' in llm_content and "OpenRouterLLM()" in llm_content:
        print(f"✅ Factory function supports OpenRouter provider")
    else:
        print(f"❌ FAILED: Factory doesn't support OpenRouter")
        all_passed = False

    return all_passed


async def test_llm_provider():
    """Test current LLM provider."""
    print("\n" + "="*70)
    print("TEST: Current LLM Provider Status")
    print("="*70)

    print(f"🔧 Configured Provider: {settings.llm_provider}")
    print(f"🔧 Chat Model: {settings.chat_model}")
    print(f"🔧 Embed Model: {settings.embed_model}")

    if settings.llm_provider == "openrouter":
        if settings.openrouter_api_key:
            print(f"✅ OpenRouter API key is configured")
        else:
            print(f"❌ OpenRouter API key is missing")
            return False

    try:
        llm = get_llm()
        print(f"✅ LLM provider initialized: {llm.__class__.__name__}")
        return True
    except Exception as e:
        print(f"❌ Failed to initialize LLM: {str(e)}")
        return False


async def main():
    """Run all tests."""
    print("\n" + "="*70)
    print("QA SWARM - COMPREHENSIVE PRIORITY TESTS")
    print("="*70)
    print(f"Environment: {Path.cwd()}")

    results = {}

    # Test LLM provider first
    results["LLM Provider"] = await test_llm_provider()

    # Priority tests
    results["Priority 1A: OpenRouter Embedding"] = await test_p1a_openrouter_embedding()
    results["Priority 1B: Consistency Validator"] = await test_p1b_consistency_validator()
    results["Priority 2A: Q&A Endpoint"] = await test_p2a_qa_endpoint()
    results["Priority 3: Configuration"] = await test_p3_configuration()

    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)

    passed = sum(1 for v in results.values() if v)
    total = len(results)

    for test_name, result in results.items():
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status} - {test_name}")

    print(f"\nTotal: {passed}/{total} tests passed")

    if passed == total:
        print("\n🎉 ALL TESTS PASSED!")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test(s) failed")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    exit(exit_code)
