"""Logins and internet exposure: the judging rules directly, then both collectors against moto."""

import json
from datetime import UTC, datetime

import pytest

from infraglance import access
from infraglance.collectors import Facts, ec2

NOW = datetime(2026, 6, 1, tzinfo=UTC)
ME = "123456789012"


def report_row(**changes) -> dict[str, str]:
    row = {
        "user": "deployer",
        "arn": f"arn:aws:iam::{ME}:user/deployer",
        "password_enabled": "false",
        "password_last_used": "N/A",
        "mfa_active": "false",
        "access_key_1_active": "false",
        "access_key_1_last_rotated": "N/A",
        "access_key_1_last_used_date": "N/A",
        "access_key_2_active": "false",
        "access_key_2_last_rotated": "N/A",
        "access_key_2_last_used_date": "N/A",
    }
    return row | changes


def test_a_password_without_mfa_is_bad_and_an_old_key_is_a_warning():
    no_mfa = access._user_login(
        report_row(password_enabled="true", password_last_used="2026-05-30T10:00:00+00:00"), "dev", False, NOW
    )
    assert (no_mfa.health, no_mfa.via) == ("bad", "Password")
    assert no_mfa.issues == ["Signs in with a password and no second factor (MFA)"]

    old_key = access._user_login(
        report_row(
            access_key_1_active="true",
            access_key_1_last_rotated="2025-06-01T00:00:00+00:00",
            access_key_1_last_used_date="2026-05-31T00:00:00+00:00",
        ),
        "dev",
        False,
        NOW,
    )
    assert (old_key.health, old_key.via, old_key.issues) == ("warn", "1 access key", ["Access key is 365 days old"])
    assert old_key.last_used == datetime(2026, 5, 31, tzinfo=UTC)

    assert access._user_login(report_row(), "dev", False, NOW).health == "off", "nothing to sign in with"


def test_the_root_user_is_fine_with_mfa_and_no_key():
    row = report_row(user="<root_account>", arn=f"arn:aws:iam::{ME}:root", password_enabled="not_supported")
    root = access._user_login(row | {"mfa_active": "true"}, "dev", True, NOW)
    assert (root.kind, root.name, root.via, root.health, root.admin) == (
        "root",
        "Root user",
        "Password with MFA",
        "ok",
        True,
    )

    with_key = access._user_login(row | {"mfa_active": "true", "access_key_1_active": "true"}, "dev", True, NOW)
    assert (with_key.health, with_key.issues) == ("bad", ["The root user has an access key"])


def role(principal, condition=None, path="/") -> dict:
    statement = {"Effect": "Allow", "Principal": principal, "Action": "sts:AssumeRole"}
    if condition:
        statement["Condition"] = condition
    return {"Arn": f"arn:aws:iam::{ME}:role{path}r", "AssumeRolePolicyDocument": {"Statement": [statement]}}


def test_who_may_assume_a_role():
    assert access._trust(role({"Service": "ecs-tasks.amazonaws.com"}), ME) is None, "only an AWS service"
    assert access._trust(role({"AWS": "arn:aws:iam::999999999999:root"}), ME) == (
        "account",
        ["All of account 999999999999"],
    )
    assert access._trust(role({"AWS": f"arn:aws:iam::{ME}:role/ci"}), ME) == ("account", ["ci in this account"])
    assert access._trust(role({"AWS": "*"}), ME) == ("anyone", ["Any AWS account"])
    assert access._trust(role("*", {"StringEquals": {"aws:PrincipalOrgID": "o-1"}}), ME) == (
        "account",
        ["Any AWS account, with conditions"],
    )

    github = f"arn:aws:iam::{ME}:oidc-provider/token.actions.githubusercontent.com"
    subject = {"StringLike": {"token.actions.githubusercontent.com:sub": "repo:acme/shop:*"}}
    assert access._trust(role({"Federated": github}, subject), ME) == ("github", ["repo:acme/shop:*"])
    assert access._trust(role({"Federated": github}), ME) == ("anyone", ["Any GitHub repository"])

    sso = f"arn:aws:iam::{ME}:saml-provider/AWSSSO_abc_DO_NOT_DELETE"
    assert access._trust(role({"Federated": sso}, path="/aws-reserved/sso.amazonaws.com/"), ME) == (
        "sso",
        ["AWS single sign-on"],
    )


@pytest.mark.parametrize(
    ("used", "public", "only_balancers", "ports", "known", "sensitive", "health"),
    [
        (False, False, True, "TCP 22", {22}, "SSH", "off"),  # attached to nothing
        (True, False, False, "TCP 8080", set(), "", "ok"),  # open, but nothing public behind it
        (True, False, False, "TCP 5432", {5432}, "PostgreSQL", "warn"),
        (True, True, True, "TCP 443", {443}, "", "ok"),  # the normal public load balancer
        (True, True, False, "TCP 443", {443}, "", "warn"),  # web straight on an instance
        (True, True, False, "TCP 8080", set(), "", "warn"),
        (True, True, False, "TCP 22", {22}, "SSH", "bad"),
        (True, True, False, "All ports", {22, 80}, "SSH", "bad"),
    ],
)
def test_how_worrying_an_open_rule_is(used, public, only_balancers, ports, known, sensitive, health):
    assert access._judge(used, public, only_balancers, ports, known, sensitive)[0] == health


def test_open_rules_are_found_with_what_uses_them(ctx):
    client = ctx.client("ec2")
    vpc = client.describe_vpcs()["Vpcs"][0]["VpcId"]
    ssh = client.create_security_group(GroupName="ssh-anywhere", Description="x", VpcId=vpc)["GroupId"]
    unused = client.create_security_group(GroupName="unused", Description="x", VpcId=vpc)["GroupId"]
    office = client.create_security_group(GroupName="office-only", Description="x", VpcId=vpc)["GroupId"]
    anywhere = [{"CidrIp": "0.0.0.0/0"}]
    client.authorize_security_group_ingress(
        GroupId=ssh, IpPermissions=[{"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22, "IpRanges": anywhere}]
    )
    client.authorize_security_group_ingress(
        GroupId=unused, IpPermissions=[{"IpProtocol": "tcp", "FromPort": 8000, "ToPort": 8010, "IpRanges": anywhere}]
    )
    client.authorize_security_group_ingress(
        GroupId=office,
        IpPermissions=[{"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22, "IpRanges": [{"CidrIp": "203.0.113.0/24"}]}],
    )
    client.run_instances(
        ImageId="ami-12345678",
        InstanceType="t3.small",
        MinCount=1,
        MaxCount=1,
        SecurityGroupIds=[ssh, office],
        TagSpecifications=[{"ResourceType": "instance", "Tags": [{"Key": "Name", "Value": "bastion"}]}],
    )
    collected = ec2.collect(ctx)
    facts = Facts()
    facts.merge(collected.facts)
    by_id = {r.id: r for r in collected.resources}

    found = {e.group_name: e for e in access.exposure(ctx, by_id, facts)}

    assert "office-only" not in found, "a rule limited to an address range is not exposure"
    assert (found["unused"].health, found["unused"].ports, found["unused"].used_by) == ("off", "TCP 8000–8010", [])
    bastion = found["ssh-anywhere"]
    assert (bastion.ports, bastion.used_by, bastion.resources) == ("TCP 22 (SSH)", ["bastion"], list(by_id))
    # moto gives instances in the default subnet a public address, like AWS does.
    assert (bastion.public, bastion.health, bastion.issue) == (True, "bad", "SSH is reachable from the internet")


def test_logins_list_users_and_roles_others_can_assume(ctx, monkeypatch):
    iam = ctx.client("iam")
    # moto does not ship AWS's own managed policies, so a policy made here stands in for AdministratorAccess.
    everything = json.dumps(
        {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}]}
    )
    admin = iam.create_policy(PolicyName="AdministratorAccess", PolicyDocument=everything)["Policy"]["Arn"]
    monkeypatch.setattr(access, "_ADMIN", admin)
    iam.create_user(UserName="deployer")
    iam.create_access_key(UserName="deployer")

    def trust(principal):
        return json.dumps({"Statement": [{"Effect": "Allow", "Principal": principal, "Action": "sts:AssumeRole"}]})

    iam.create_role(RoleName="task", AssumeRolePolicyDocument=trust({"Service": "ecs-tasks.amazonaws.com"}))
    iam.create_role(RoleName="partner", AssumeRolePolicyDocument=trust({"AWS": "arn:aws:iam::999999999999:root"}))
    iam.create_role(RoleName="open", AssumeRolePolicyDocument=trust({"AWS": "*"}))
    iam.attach_role_policy(RoleName="partner", PolicyArn=admin)

    found, service_roles = access.logins(ctx.session, "dev", ME, datetime.now(UTC))
    by_name = {login.name: login for login in found}

    assert service_roles == 1
    assert {"deployer", "partner", "open"} <= set(by_name) and "task" not in by_name
    assert (by_name["deployer"].kind, by_name["deployer"].via) == ("user", "1 access key")
    assert (by_name["partner"].kind, by_name["partner"].via, by_name["partner"].admin) == (
        "account",
        "All of account 999999999999",
        True,
    )
    assert "Another AWS account has administrator access" in by_name["partner"].issues
    assert (by_name["open"].kind, by_name["open"].health) == ("anyone", "bad")
