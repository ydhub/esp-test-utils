"""CI and local test artifact storage.

``upload_ci_xunit`` stores one raw xUnit XML in the ``idf-artifacts`` bucket at
``{project}/{commit}/XUNIT_RESULT_{job_id}.xml``, the key infra-dashboard reads.

The client currently uses the MinIO SDK behind :class:`S3Client`. Keep this
adapter independent of that SDK so it can switch to boto3 for RustFS later.
"""

import configparser
import logging
import os
import xml.etree.ElementTree as ET

import esptest.common.compat_typing as t

logger = logging.getLogger('artifact')

CI_XUNIT_BUCKET = 'idf-artifacts'
_MERGED_XUNIT_NAME = 'XUNIT_RESULT.merged.xml'
_MERGED_BUILD_SUMMARY_NAME = 'build_summary.merged.xml'


def build_ci_artifact_key(project_path: str, commit_sha: str, filename: str) -> str:
    """Return ``{project}/{commit}/{filename}`` in the CI artifact bucket."""
    return f'{project_path.strip("/")}/{commit_sha}/{filename}'


def build_ci_xunit_key(project_path: str, commit_sha: str, job_id: str) -> str:
    """Return the infra-dashboard object key for one job's xUnit report."""
    return build_ci_artifact_key(project_path, commit_sha, f'XUNIT_RESULT_{job_id}.xml')


def build_ci_build_summary_key(project_path: str, commit_sha: str, job_id: str) -> str:
    """Return the CI object key for one job's build summary."""
    return build_ci_artifact_key(project_path, commit_sha, f'build_summary_{job_id}.xml')


def _is_xunit_report(name: str) -> bool:
    if name == _MERGED_XUNIT_NAME:
        return False
    return name == 'XUNIT_RESULT.xml' or (name.startswith('XUNIT_RESULT_') and name.endswith('.xml'))


def _is_build_summary(name: str) -> bool:
    if name == _MERGED_BUILD_SUMMARY_NAME:
        return False
    return name.startswith('build_summary') and name.endswith('.xml')


def _iter_matching_files(log_dir: str, matcher: t.Callable[[str], bool]) -> t.List[str]:
    found = []
    for root, _, files in os.walk(log_dir):
        for name in files:
            if matcher(name):
                found.append(os.path.join(root, name))
    return sorted(found)


def _merge_xunit_reports(paths: t.List[str], dest: str) -> str:
    suites: t.List[ET.Element] = []
    cases: t.List[ET.Element] = []
    for path in paths:
        root = ET.parse(path).getroot()
        found_suites = list(root) if root.tag == 'testsuites' else [root]
        for suite in found_suites:
            if suite.tag != 'testsuite':
                continue
            suites.append(suite)
            cases.extend(child for child in list(suite) if child.tag == 'testcase')
    failures = sum(1 for case in cases if case.find('failure') is not None)
    errors = sum(1 for case in cases if case.find('error') is not None and case.find('failure') is None)
    skipped = sum(1 for case in cases if case.find('skipped') is not None)
    duration = sum(float(case.get('time') or 0) for case in cases)
    attrs = {
        'name': 'merged',
        'tests': str(len(cases)),
        'failures': str(failures),
        'errors': str(errors),
        'skipped': str(skipped),
        'time': f'{duration:.6f}'.rstrip('0').rstrip('.') or '0',
    }
    root = ET.Element('testsuites', attrs)
    for suite in suites:
        root.append(suite)
    ET.ElementTree(root).write(dest, encoding='utf-8', xml_declaration=True)
    return dest


def collect_xunit_reports(log_dir: str) -> str:
    """Return one xUnit report under *log_dir*.

    Several reports are merged into ``XUNIT_RESULT.merged.xml``. That file is
    not a source, so a later call rewrites the same path and content.
    """
    found = _iter_matching_files(log_dir, _is_xunit_report)
    if not found:
        raise FileNotFoundError(f'no xunit report under {log_dir}')
    if len(found) == 1:
        return found[0]
    return _merge_xunit_reports(found, os.path.join(log_dir, _MERGED_XUNIT_NAME))


def collect_build_summary(log_dir: str) -> str:
    """Return one build summary report under *log_dir*.

    Several reports are merged into ``build_summary.merged.xml``. That file is
    not a source, so a later call rewrites the same path and content.
    """
    found = _iter_matching_files(log_dir, _is_build_summary)
    if not found:
        raise FileNotFoundError(f'no build summary under {log_dir}')
    if len(found) == 1:
        return found[0]
    return _merge_xunit_reports(found, os.path.join(log_dir, _MERGED_BUILD_SUMMARY_NAME))


def upload_ci_xunit(
    client: t.Any,
    log_dir: str,
    *,
    project_path: str,
    commit_sha: str,
    job_id: str,
    ignore_empty: bool = False,
) -> t.Optional[str]:
    """Upload the merged xUnit report and return its object key.

    When *ignore_empty* is True, a missing *log_dir* or no matching report logs
    a warning and returns ``None`` instead of raising ``FileNotFoundError``.

    Raises:
        FileNotFoundError: *log_dir* has no xUnit report and *ignore_empty* is False.
    """
    if not os.path.isdir(log_dir):
        if ignore_empty:
            logger.warning('Log directory does not exist, skipping xunit upload: %s', log_dir)
            return None
        raise FileNotFoundError(f'log directory not found: {log_dir}')
    try:
        report = collect_xunit_reports(log_dir)
    except FileNotFoundError:
        if ignore_empty:
            logger.warning('No xunit report under %s, skipping upload', log_dir)
            return None
        raise
    key = build_ci_xunit_key(project_path, commit_sha, job_id)
    client.put_file(CI_XUNIT_BUCKET, key, report)
    logger.info('Uploaded xunit report to s3://%s/%s', CI_XUNIT_BUCKET, key)
    return key


def upload_ci_build_summary(
    client: t.Any,
    log_dir: str,
    *,
    project_path: str,
    commit_sha: str,
    job_id: str,
    ignore_empty: bool = False,
) -> t.Optional[str]:
    """Upload the merged build summary and return its object key.

    When *ignore_empty* is True, a missing *log_dir* or no matching report logs
    a warning and returns ``None`` instead of raising ``FileNotFoundError``.

    Raises:
        FileNotFoundError: *log_dir* has no build summary and *ignore_empty* is False.
    """
    if not os.path.isdir(log_dir):
        if ignore_empty:
            logger.warning('Log directory does not exist, skipping build summary upload: %s', log_dir)
            return None
        raise FileNotFoundError(f'log directory not found: {log_dir}')
    try:
        report = collect_build_summary(log_dir)
    except FileNotFoundError:
        if ignore_empty:
            logger.warning('No build summary under %s, skipping upload', log_dir)
            return None
        raise
    key = build_ci_build_summary_key(project_path, commit_sha, job_id)
    client.put_file(CI_XUNIT_BUCKET, key, report)
    logger.info('Uploaded build summary to s3://%s/%s', CI_XUNIT_BUCKET, key)
    return key


def download_ci_xunit(
    client: t.Any,
    dest: str,
    *,
    project_path: str,
    commit_sha: str,
    job_id: str,
) -> str:
    """Download one job's xUnit report and return its object key."""
    key = build_ci_xunit_key(project_path, commit_sha, job_id)
    client.get_file(CI_XUNIT_BUCKET, key, dest)
    return key


def download_ci_build_summary(
    client: t.Any,
    dest: str,
    *,
    project_path: str,
    commit_sha: str,
    job_id: str,
) -> str:
    """Download one job's build summary and return its object key."""
    key = build_ci_build_summary_key(project_path, commit_sha, job_id)
    client.get_file(CI_XUNIT_BUCKET, key, dest)
    return key


def parse_s3_endpoint(server: str) -> t.Tuple[str, bool]:
    """Return ``(host, secure)``. ``http://`` disables TLS."""
    if server.startswith('https://'):
        return server[len('https://') :].rstrip('/'), True
    if server.startswith('http://'):
        return server[len('http://') :].rstrip('/'), False
    return server.rstrip('/'), True


class S3Client:
    """Object storage used by artifact upload and download.

    Callers use :meth:`put_file` and :meth:`get_file`. The backend is the MinIO
    SDK for now. Replace that SDK with boto3 when the server moves to RustFS;
    RustFS and other S3 endpoints are expected to stay behind this class.
    """

    def __init__(self, backend: t.Any) -> None:
        self._backend = backend

    def put_file(self, bucket: str, key: str, file_path: str) -> None:
        """Upload a local file to ``bucket/key``."""
        self._backend.fput_object(bucket, key, file_path)

    def get_file(self, bucket: str, key: str, file_path: str) -> None:
        """Download ``bucket/key`` to a local file."""
        self._backend.fget_object(bucket, key, file_path)


def _credentials_from_file(secret_file: str) -> t.Tuple[str, str]:
    credentials = configparser.ConfigParser()
    if not credentials.read(secret_file):
        raise FileNotFoundError(f'S3 credentials file not found: {secret_file}')
    profile = os.environ.get('AWS_PROFILE', 'default')
    if profile not in credentials:
        raise ValueError(f'S3 credentials profile not found: {profile}')
    section = credentials[profile]
    access_key = section.get('aws_access_key_id', '')
    secret_key = section.get('aws_secret_access_key', '')
    if not access_key or not secret_key:
        raise ValueError(f'S3 credentials profile is incomplete: {profile}')
    return access_key, secret_key


def s3_client(secret_file: t.Optional[str] = None) -> S3Client:
    """Build an S3 client from AWS CLI-compatible credentials.

    ``AWS_*`` variables and ``AWS_SHARED_CREDENTIALS_FILE`` match the AWS CLI.
    The old ``IDF_S3_*`` variables remain as a compatibility fallback.
    ``secret_file`` uses the standard AWS credentials INI format.

    The current backend is the MinIO SDK. Switch the body of this function to
    boto3 when the server moves to RustFS.
    """
    try:
        import urllib3
        from minio import Minio
    except ImportError as exc:
        raise ImportError('Install S3 support with: pip install "esp-test-utils[idfci]"') from exc
    server = os.environ.get('AWS_ENDPOINT_URL') or os.environ.get('IDF_S3_SERVER')
    secret_file = secret_file or os.environ.get('AWS_SHARED_CREDENTIALS_FILE')
    access_key: t.Optional[str] = None
    secret_key: t.Optional[str] = None
    if secret_file:
        access_key, secret_key = _credentials_from_file(secret_file)
    else:
        access_key = os.environ.get('AWS_ACCESS_KEY_ID') or os.environ.get('IDF_S3_ACCESS_KEY')
        secret_key = os.environ.get('AWS_SECRET_ACCESS_KEY') or os.environ.get('IDF_S3_SECRET_KEY')
    if not server or not access_key or not secret_key:
        raise ValueError(
            'AWS_ENDPOINT_URL, AWS_ACCESS_KEY_ID, and AWS_SECRET_ACCESS_KEY '
            '(or AWS_SHARED_CREDENTIALS_FILE) are required'
        )
    endpoint, secure = parse_s3_endpoint(server)
    backend = Minio(
        endpoint,
        access_key=access_key,
        secret_key=secret_key,
        secure=secure,
        http_client=urllib3.PoolManager(
            num_pools=10,
            timeout=urllib3.Timeout.DEFAULT_TIMEOUT,
            retries=urllib3.Retry(
                total=5,
                backoff_factor=0.2,
                status_forcelist=[500, 502, 503, 504],
            ),
        ),
    )
    return S3Client(backend)


def ci_artifact_target() -> t.Tuple[str, str, str]:
    """Return ``(project, commit, job_id)`` from the CI environment."""
    project_path = os.environ.get('CI_PROJECT_PATH') or 'espressif/esp-idf'
    commit_sha = os.environ.get('PIPELINE_COMMIT_SHA') or os.environ.get('CI_COMMIT_SHA') or ''
    job_id = os.environ.get('CI_JOB_ID') or '0'
    if not commit_sha:
        raise ValueError('PIPELINE_COMMIT_SHA and CI_COMMIT_SHA are empty')
    return project_path, commit_sha, job_id
