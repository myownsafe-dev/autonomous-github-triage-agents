import pytest

from evals.run_eval import run_evaluation


@pytest.mark.asyncio
async def test_offline_evaluation_runs_cleanly():
    summary = await run_evaluation(live=False)
    assert summary["mode"] == "offline"
    assert summary["total_cases"] == 10
    assert summary["duplicate_recall"] == "1/1"
    assert summary["sandbox_accuracy"] == "2/2"
