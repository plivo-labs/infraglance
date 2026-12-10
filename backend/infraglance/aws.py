"""AWS sessions for the configured accounts. Infraglance only ever makes read-only calls."""

import boto3

from infraglance.config import Account


def session_for(account: Account) -> boto3.Session:
    """The process's own credentials, or the account's role assumed from them.

    Called once per collection run, so assumed-role credentials (valid for an hour) are always fresh."""
    base = boto3.Session()
    if not account.role_arn:
        return base
    creds = base.client("sts").assume_role(RoleArn=account.role_arn, RoleSessionName="infraglance")["Credentials"]
    return boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
    )


def account_id(session: boto3.Session) -> str:
    return session.client("sts").get_caller_identity()["Account"]
