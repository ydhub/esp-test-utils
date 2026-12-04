#! /usr/bin/env python3
"""Command-line wrapper for CI and test artifact upload and download."""

import argparse
import logging

import esptest.common.compat_typing as t
from esptest.tools.artifact import (
    ci_artifact_target,
    download_ci_build_summary,
    download_ci_xunit,
    s3_client,
    upload_ci_build_summary,
    upload_ci_xunit,
)

PROFILES = ('ci', 'qa-test')


def _add_profile(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        '--profile',
        choices=PROFILES,
        default='ci',
        help='Artifact layout. Defaults to ci, which matches idf-ci.',
    )
    parser.add_argument(
        '--secret-file',
        help='AWS credentials INI file; defaults to AWS_SHARED_CREDENTIALS_FILE.',
    )


def parse_args(argv: t.Optional[t.List[str]] = None) -> argparse.Namespace:
    """Parse ``esp-artifact`` arguments."""
    parser = argparse.ArgumentParser(prog='esp-artifact', description='Upload or download CI and test artifacts.')
    actions = parser.add_subparsers(dest='action', required=True)

    upload = actions.add_parser('upload', help='Upload an artifact.')
    upload_kinds = upload.add_subparsers(dest='kind', required=True)
    xunit_upload = upload_kinds.add_parser('xunit', help='Upload xUnit XML reports.')
    _add_profile(xunit_upload)
    xunit_upload.add_argument('--log-dir', required=True, help='Directory that contains the xUnit reports.')
    xunit_upload.add_argument(
        '--ignore-empty',
        action='store_true',
        help='Log a warning and exit 0 when --log-dir is missing or has no matching reports.',
    )

    summary_upload = upload_kinds.add_parser('build-summary', help='Upload build_summary*.xml files.')
    _add_profile(summary_upload)
    summary_upload.add_argument('--log-dir', required=True, help='Directory that contains build_summary*.xml.')
    summary_upload.add_argument(
        '--ignore-empty',
        action='store_true',
        help='Log a warning and exit 0 when --log-dir is missing or has no matching reports.',
    )

    bins_upload = upload_kinds.add_parser('test-bins', help='Upload test binaries. Not implemented.')
    _add_profile(bins_upload)
    bins_upload.add_argument('--build-dir', required=True, help='Build directory.')

    download = actions.add_parser('download', help='Download an artifact.')
    download_kinds = download.add_subparsers(dest='kind', required=True)
    xunit_download = download_kinds.add_parser('xunit', help='Download an xUnit XML report.')
    _add_profile(xunit_download)
    xunit_download.add_argument('--out', required=True, help='Destination file.')

    summary_download = download_kinds.add_parser('build-summary', help='Download a build summary.')
    _add_profile(summary_download)
    summary_download.add_argument('--out', required=True, help='Destination file.')

    bins_download = download_kinds.add_parser('test-bins', help='Download test binaries. Not implemented.')
    _add_profile(bins_download)
    bins_download.add_argument('--out', required=True, help='Destination file.')
    return parser.parse_args(argv)


def main(argv: t.Optional[t.List[str]] = None) -> None:
    """Run ``esp-artifact``."""
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    args = parse_args(argv)
    if args.profile != 'ci' or args.kind == 'test-bins':
        raise NotImplementedError(f'{args.action} {args.kind} --profile {args.profile} is not implemented')
    project_path, commit_sha, job_id = ci_artifact_target()
    client = s3_client(args.secret_file)
    if args.action == 'upload' and args.kind == 'xunit':
        upload_ci_xunit(
            client,
            args.log_dir,
            project_path=project_path,
            commit_sha=commit_sha,
            job_id=job_id,
            ignore_empty=args.ignore_empty,
        )
        return
    if args.action == 'upload' and args.kind == 'build-summary':
        upload_ci_build_summary(
            client,
            args.log_dir,
            project_path=project_path,
            commit_sha=commit_sha,
            job_id=job_id,
            ignore_empty=args.ignore_empty,
        )
        return
    if args.action == 'download' and args.kind == 'xunit':
        download_ci_xunit(client, args.out, project_path=project_path, commit_sha=commit_sha, job_id=job_id)
        return
    if args.action == 'download' and args.kind == 'build-summary':
        download_ci_build_summary(client, args.out, project_path=project_path, commit_sha=commit_sha, job_id=job_id)
        return
    raise NotImplementedError(f'{args.action} {args.kind} --profile {args.profile} is not implemented')


if __name__ == '__main__':
    main()
