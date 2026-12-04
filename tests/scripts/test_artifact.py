from pathlib import Path

import pytest

from esptest.common.compat_typing import List
from esptest.scripts import artifact
from esptest.tools import artifact as artifact_store


def test_http_endpoint_disables_tls() -> None:
    assert artifact_store.parse_s3_endpoint('http://s3.example:9000') == ('s3.example:9000', False)
    assert artifact_store.parse_s3_endpoint('https://s3.example') == ('s3.example', True)


def test_credentials_file_uses_aws_cli_format(tmp_path: Path) -> None:
    credentials = tmp_path / 'credentials'
    credentials.write_text(
        '[default]\naws_access_key_id = file-key\naws_secret_access_key = file-secret\n',
        encoding='utf-8',
    )

    assert artifact_store._credentials_from_file(str(credentials)) == ('file-key', 'file-secret')


def test_ci_xunit_key_matches_dashboard_lookup() -> None:
    key = artifact_store.build_ci_xunit_key('espressif/esp-idf', 'abc123', '86993357')
    assert key == 'espressif/esp-idf/abc123/XUNIT_RESULT_86993357.xml'


def test_upload_ci_xunit_puts_raw_xml(tmp_path: Path) -> None:
    report = tmp_path / 'XUNIT_RESULT.xml'
    report.write_text('<testsuites/>', encoding='utf-8')
    client = _FakeClient()

    key = artifact_store.upload_ci_xunit(
        client,
        str(tmp_path),
        project_path='espressif/esp-idf',
        commit_sha='deadbeef',
        job_id='42',
    )

    assert key == 'espressif/esp-idf/deadbeef/XUNIT_RESULT_42.xml'
    assert client.uploaded == ('idf-artifacts', key, '<testsuites/>')


def test_collect_xunit_reports_merges_stably(tmp_path: Path) -> None:
    (tmp_path / 'XUNIT_RESULT_2.xml').write_text(
        '<testsuites><testsuite name="b"><testcase name="second" time="2"/></testsuite></testsuites>',
        encoding='utf-8',
    )
    (tmp_path / 'XUNIT_RESULT_1.xml').write_text(
        '<testsuites><testsuite name="a">'
        '<testcase name="first" time="1"><failure message="x"/></testcase>'
        '</testsuite></testsuites>',
        encoding='utf-8',
    )

    first = artifact_store.collect_xunit_reports(str(tmp_path))
    first_text = Path(first).read_text(encoding='utf-8')
    second = artifact_store.collect_xunit_reports(str(tmp_path))
    second_text = Path(second).read_text(encoding='utf-8')

    assert first == second
    assert first_text == second_text
    assert first_text.index('first') < first_text.index('second')
    assert first_text.count('<testcase') == 2


def test_upload_ci_xunit_requires_a_report(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match='xunit'):
        artifact_store.upload_ci_xunit(
            _FakeClient(),
            str(tmp_path),
            project_path='espressif/esp-idf',
            commit_sha='deadbeef',
            job_id='42',
        )


def test_parse_upload_xunit_ci() -> None:
    args = artifact.parse_args(['upload', 'xunit', '--log-dir', 'logs'])
    assert args.action == 'upload'
    assert args.kind == 'xunit'
    assert args.profile == 'ci'
    assert args.log_dir == 'logs'
    assert args.secret_file is None


def test_parse_upload_xunit_accepts_aws_credentials_file() -> None:
    args = artifact.parse_args(
        ['upload', 'xunit', '--profile', 'ci', '--secret-file', 's3-credentials', '--log-dir', 'logs']
    )
    assert args.secret_file == 's3-credentials'


def test_main_uploads_ci_xunit_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    report = tmp_path / 'nested' / 'XUNIT_RESULT.xml'
    report.parent.mkdir()
    report.write_text('<testsuites/>', encoding='utf-8')
    monkeypatch.setenv('CI_PROJECT_PATH', 'qa/idf')
    monkeypatch.setenv('PIPELINE_COMMIT_SHA', 'abc')
    monkeypatch.setenv('CI_JOB_ID', '7')
    client = _FakeClient()
    monkeypatch.setattr(artifact, 's3_client', lambda _secret_file=None: client)

    artifact.main(['upload', 'xunit', '--profile', 'ci', '--log-dir', str(tmp_path)])

    assert client.uploaded is not None
    assert client.uploaded[0] == 'idf-artifacts'
    assert client.uploaded[1] == 'qa/idf/abc/XUNIT_RESULT_7.xml'


def test_main_uploads_build_summary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    report = tmp_path / 'build_summary_107586842.xml'
    report.write_text('<testsuites/>', encoding='utf-8')
    monkeypatch.setenv('CI_PROJECT_PATH', 'espressif/esp-idf')
    monkeypatch.setenv('PIPELINE_COMMIT_SHA', 'f973472c4954fd6ee218b4cfd84339bbff5a7bea')
    client = _FakeClient()
    monkeypatch.setattr(artifact, 's3_client', lambda _secret_file=None: client)

    artifact.main(['upload', 'build-summary', '--log-dir', str(tmp_path)])

    assert client.uploaded[1] == (
        'espressif/esp-idf/f973472c4954fd6ee218b4cfd84339bbff5a7bea/build_summary_107586842.xml'
    )


def test_main_downloads_xunit_and_build_summary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('CI_PROJECT_PATH', 'espressif/esp-idf')
    monkeypatch.setenv('PIPELINE_COMMIT_SHA', 'abc')
    monkeypatch.setenv('CI_JOB_ID', '7')
    client = _FakeClient()
    monkeypatch.setattr(artifact, 's3_client', lambda _secret_file=None: client)
    xunit_out = tmp_path / 'xunit.xml'
    summary_out = tmp_path / 'summary.xml'

    artifact.main(['download', 'xunit', '--out', str(xunit_out)])
    artifact.main(['download', 'build-summary', '--out', str(summary_out)])

    assert client.downloads == [
        ('idf-artifacts', 'espressif/esp-idf/abc/XUNIT_RESULT_7.xml', str(xunit_out)),
        ('idf-artifacts', 'espressif/esp-idf/abc/build_summary_7.xml', str(summary_out)),
    ]


@pytest.mark.parametrize(
    'argv',
    [
        ['upload', 'xunit', '--profile', 'qa-test', '--log-dir', 'logs'],
        ['upload', 'test-bins', '--profile', 'ci', '--build-dir', 'build'],
        ['download', 'test-bins', '--profile', 'ci', '--out', 'bins.zip'],
    ],
)
def test_unimplemented_artifact_commands_fail(argv: List[str]) -> None:
    with pytest.raises(NotImplementedError):
        artifact.main(argv)


class _FakeClient:
    def __init__(self) -> None:
        self.uploaded: tuple = ()
        self.downloads: List[tuple] = []

    def put_file(self, bucket: str, key: str, file_path: str) -> None:
        self.uploaded = (bucket, key, Path(file_path).read_text(encoding='utf-8'))

    def get_file(self, bucket: str, key: str, file_path: str) -> None:
        self.downloads.append((bucket, key, file_path))
