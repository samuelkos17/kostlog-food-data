"""The workflow's text: the dump streams into the build and is never stored, and a cut stream publishes nothing."""

import re
from pathlib import Path

WORKFLOW = (Path(__file__).parent.parent / ".github" / "workflows" / "build.yml").read_text()
DUMP_URL = "https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz"


def steps():
    """Each step's name -> its text, up to the next step."""
    parts = re.split(r"\n      - ", WORKFLOW)[1:]
    out = {}
    for part in parts:
        name = re.search(r"name: (.+)", part)
        out[name.group(1).strip() if name else part.splitlines()[0]] = part
    return out


BUILD = steps()["Build every country"]
# The workflow's commands, without its comments.
COMMANDS = [line for line in WORKFLOW.splitlines() if not line.strip().startswith("#")]


def test_the_build_step_sets_pipefail_before_its_pipe():
    assert "set -o pipefail" in BUILD
    assert BUILD.index("set -o pipefail") < BUILD.index("curl ")


def test_the_dump_is_piped_from_curl_through_gzip_into_the_build():
    assert re.search(r'curl -fsSL --speed-limit 1024 --speed-time 300 "\$DUMP_URL" \| gzip -dc \| \.venv/bin/python -I -m foodfiles\.build --dump - ', BUILD)


def test_a_stalled_stream_fails_its_attempt():
    # Under 1 KB/s for 5 minutes ends curl, so the attempt fails and the next one runs.
    curl = next(line for line in BUILD.splitlines() if "curl " in line and not line.strip().startswith("#"))
    assert "--speed-limit 1024" in curl
    assert "--speed-time 300" in curl


def test_no_step_runs_after_a_failed_one():
    # The publish steps run only after a successful build: out/ of a failed one is never published.
    assert not re.search(r"^\s*(-\s+)?(if|continue-on-error):", WORKFLOW, re.M)


def test_no_curl_retries():
    # A retry would send the stream's start a second time into the same pipe.
    curls = [line for line in COMMANDS if "curl" in line]
    assert curls
    assert not any("--retry" in line for line in curls)


def test_no_step_writes_the_dump_to_a_file():
    assert "Download" not in "".join(steps())
    assert "RUNNER_TEMP" not in WORKFLOW
    for line in COMMANDS:
        if "curl" in line:
            assert not re.search(r"(^|\s)(-o|--output|-O|--remote-name)(\s|$)", line)
            assert ">" not in line.split("curl", 1)[1]
    assert "tee" not in BUILD


def test_the_address_is_the_jsonl_dumps_and_no_parquet_is_left():
    assert f"DUMP_URL: {DUMP_URL}\n" in WORKFLOW
    assert "parquet" not in WORKFLOW.lower()
    assert "huggingface" not in WORKFLOW.lower()
    assert "--export" not in BUILD and "--limit" not in BUILD


def test_the_release_publishes_the_country_files_and_index_v2_and_not_index_json():
    publish = steps()["Publish the release"]
    assert "out/*.sqlite.gz" in publish
    assert "out/index-v2.json" in publish
    assert not re.search(r"out/index\.json", WORKFLOW)


def test_the_build_is_tried_three_times_each_from_an_emptied_out():
    loop = re.search(r"for attempt in 1 2 3; do\n(.*?)\n\s*done", BUILD, re.S)
    assert loop
    body = loop.group(1)
    assert "rm -rf out" in body
    assert body.index("rm -rf out") < body.index("curl ")
    # A failed attempt leaves the loop for the next; a successful one ends the step at once.
    assert "exit 0" in body
    assert re.search(r"done\n\s*exit 1", BUILD)


def test_the_schedule_tag_replacement_and_keep_three_stay():
    assert 'cron: "0 4 2 * *"' in WORKFLOW
    assert 'tag="data-$(date -u +%F)"' in BUILD
    assert 'gh release delete "$TAG" --yes --cleanup-tag' in WORKFLOW
    assert "Keep the newest three releases" in steps()


PUBLISH = steps()["Publish the release"]


def test_the_release_is_a_draft_until_every_file_is_up():
    # A draft has no files at first: none goes up with the create, so phones never see a release missing some.
    create = re.search(r'gh release create "\$TAG"[^\n]*', PUBLISH)
    assert create
    assert "--draft" in create.group(0)
    assert ".sqlite.gz" not in create.group(0)
    assert "index-v2.json" not in create.group(0)
    publish = re.search(r'gh release edit "\$TAG" --draft=false --latest', PUBLISH)
    assert publish
    assert PUBLISH.index("gh release upload") < publish.start()


def test_the_files_go_up_one_at_a_time_with_a_pause_and_retries():
    # 237 files uploaded at once broke GitHub's secondary rate limit (the first run, 8 Dec 2026).
    loop = re.search(r"for f in out/\*\.sqlite\.gz out/index-v2\.json; do\n(.*?)\n          done", PUBLISH, re.S)
    assert loop
    body = loop.group(1)
    assert 'gh release upload "$TAG" "$f" --clobber' in body
    assert re.search(r"for try in 1 2 3 4 5; do", body)
    assert re.search(r"sleep \$\(\(try \* 60\)\)", body)
    assert re.search(r"\n            sleep 2$", body)
