"""Core of AutoPromptix: decorators, test runs, scoring and prompt improvement."""

from .decorators import (
    auto_test,
    autopromptix,
    clear_test_registry,
    client,
    desiredoutput,
    get_function_metadata,
    get_test_registry,
    prompt_template,
    self_test_k,
    self_test_system_prompt,
    self_test_temperature,
    selftest,
    test,
    test_config,
    test_context,
)
from .accounts import Accounts
from .budgets import BudgetExceeded
from .cache import reset_cache
from .comparison import PromptComparison
from .diagnosis import FailureAnalysis, diagnose, diagnose_run, explain_failures
from .insights import Insights
from .llm_integration import (
    AnthropicProvider,
    GeminiProvider,
    LangChainProvider,
    LLMProvider,
    MockProvider,
    OpenAIProvider,
    ask_llm,
    get_provider,
    reset_provider,
    set_provider,
)
from .monitoring import CallWatcher, Monitor
from .period_report import PeriodReport
from .plugins import plugins
from .pool_assistant import PoolAssistant
from .pool_quality import check_pool
from .prompt_improver import PromptAnalysis, PromptImprovement, PromptImprover
from .prompt_optimizer import (
    PromptOptimizer,
    optimize_many,
    optimize_prompt_simple,
    optimize_prompt_streaming,
)
from .quality import assess
from .refactoring import Refactoring, find_suggestions
from .reports import render_reports, write_report
from .runtime import use_param, use_prompt
from .scorer import (
    composite_score,
    contains_score,
    cosine_similarity,
    evaluate_prompt_quality,
    exact_score,
    final_score_with_forbidden_check,
    json_score,
    keyword_coverage,
    rouge_l_score,
    similarity_score,
    structure_score,
)
from .storage import StorageManager
from .test_data_pool import (
    NotInPoolError,
    PoolConflictError,
    TestCase,
    TestDataPool,
    TestDataPoolManager,
)
from .test_runner import TestResult, TestRunner, TestRunReport
from .usage import Usage, report_usage
from .webhooks import Webhooks

# Shared instances. They touch the disk on first use, not on import.
storage = StorageManager()
accounts = Accounts(storage)
usage = Usage(storage)
prompt_improver = PromptImprover(storage)
test_data_manager = TestDataPoolManager()
test_runner = TestRunner(storage, prompt_improver, test_data_manager, usage)
pool_assistant = PoolAssistant(test_runner)
insights = Insights(storage, prompt_improver)
webhooks = Webhooks(storage)
test_runner.add_run_callback(webhooks.run_finished)
usage.budgets.add_alert_callback(webhooks.send)
failure_analysis = FailureAnalysis(storage)
period_report = PeriodReport(storage, insights, failure_analysis)
prompt_comparison = PromptComparison(storage, test_runner)
refactoring = Refactoring(storage, test_runner)
monitor = Monitor(storage, webhooks.send)
call_watcher = CallWatcher(storage, monitor, usage.budgets)

__all__ = [
    # Decorators
    "autopromptix",
    "test",
    "test_config",
    "prompt_template",
    "auto_test",
    "test_context",
    "use_prompt",
    "use_param",
    # Older decorator names
    "selftest",
    "desiredoutput",
    "self_test_system_prompt",
    "self_test_temperature",
    "self_test_k",
    "client",
    # Registry
    "get_test_registry",
    "get_function_metadata",
    "clear_test_registry",
    # Shared instances
    "storage",
    "accounts",
    "prompt_improver",
    "test_runner",
    "test_data_manager",
    "pool_assistant",
    "insights",
    "period_report",
    "webhooks",
    "failure_analysis",
    "prompt_comparison",
    "refactoring",
    "monitor",
    "call_watcher",
    # Analysis
    "assess",
    "diagnose",
    "diagnose_run",
    "explain_failures",
    "find_suggestions",
    "FailureAnalysis",
    "PromptComparison",
    "Refactoring",
    "Monitor",
    "CallWatcher",
    "usage",
    # Classes
    "StorageManager",
    "Accounts",
    "PromptImprover",
    "PromptImprovement",
    "PromptAnalysis",
    "TestRunner",
    "Insights",
    "Webhooks",
    "TestRunReport",
    "TestResult",
    "TestDataPoolManager",
    "TestDataPool",
    "TestCase",
    "PoolAssistant",
    "PoolConflictError",
    "NotInPoolError",
    "check_pool",
    # Optimization
    "PromptOptimizer",
    "optimize_many",
    "optimize_prompt_simple",
    "optimize_prompt_streaming",
    # Reports
    "render_reports",
    "write_report",
    # Scoring
    "similarity_score",
    "exact_score",
    "contains_score",
    "json_score",
    "cosine_similarity",
    "rouge_l_score",
    "keyword_coverage",
    "structure_score",
    "composite_score",
    "final_score_with_forbidden_check",
    "evaluate_prompt_quality",
    # LLM providers
    "LLMProvider",
    "OpenAIProvider",
    "AnthropicProvider",
    "GeminiProvider",
    "LangChainProvider",
    "MockProvider",
    "get_provider",
    "set_provider",
    "reset_provider",
    "ask_llm",
    "reset_cache",
    # Usage and budgets
    "Usage",
    "report_usage",
    "BudgetExceeded",
    # Plugins
    "plugins",
]
