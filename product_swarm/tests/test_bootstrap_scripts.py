import os
import subprocess
from pathlib import Path

ROOT = Path("/home/daniel/GlassesAI/product_swarm")


def test_bootstrap_script_syntax() -> None:
    result = subprocess.run(
        ["bash", "-n", str(ROOT / "scripts" / "bootstrap.sh")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_bootstrap_dry_run_prints_next_commands() -> None:
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "bootstrap.sh"), "--dry-run"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "[bootstrap] next commands:" in result.stdout
    assert "PYTHONPATH=. python -m app.main --image /path/to/image.jpg" in result.stdout
    assert "state_resume.json" in result.stdout
    assert "data/review_packets" not in result.stdout


def test_openrouter_script_syntax() -> None:
    result = subprocess.run(
        ["bash", "-n", str(ROOT / "scripts" / "bootstrap_openrouter_env.sh")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_openrouter_dry_run_with_temp_env(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "ENABLE_OPENROUTER=true",
                "OPENROUTER_API_KEY=",
                "ORCHESTRATOR_MODEL=openrouter/free",
                "ORCHESTRATOR_PROVIDER_SORT=latency",
                "MAX_LLM_CALLS_PER_JOB=24",
                "MAX_LLM_CALLS_PER_CROP=4",
                "MAX_REVIEW_CALLS_PER_PAGE=2",
            ]
        ),
        encoding="utf-8",
    )
    env = os.environ.copy()
    result = subprocess.run(
        [
            "bash",
            str(ROOT / "scripts" / "bootstrap_openrouter_env.sh"),
            "--dry-run",
            "--env-file",
            str(env_file),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "[openrouter] env file:" in result.stdout
    assert "[openrouter] dry run enabled" in result.stdout
    assert "model routing summary" in result.stdout
