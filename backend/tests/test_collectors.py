"""Each collector against moto's in-memory AWS: no network, no real account."""

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from infraglance import collect, config
from infraglance.collectors import COLLECTORS, Context, alb, ec2, ecs, rds, sqs

REGION = "us-east-1"


@pytest.fixture
def ctx(monkeypatch):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        yield Context("dev", "123456789012", REGION, "Service", boto3.Session(region_name=REGION))


def by_name(collected):
    return {r.name: r for r in collected.resources}


def tags(**kv):
    return [{"Key": k, "Value": v} for k, v in kv.items()]


def test_ec2_states_names_and_groups(ctx):
    client = ctx.client("ec2")

    def run(**kv):
        spec = [{"ResourceType": "instance", "Tags": tags(**kv)}] if kv else []
        made = client.run_instances(
            ImageId="ami-12345678", InstanceType="t3.small", MinCount=1, MaxCount=1, TagSpecifications=spec
        )
        return made["Instances"][0]["InstanceId"]

    run(Name="web-1", Service="web")
    stopped, gone, unnamed = run(Name="batch-1"), run(Name="old"), run()
    client.stop_instances(InstanceIds=[stopped])
    client.terminate_instances(InstanceIds=[gone])

    got = by_name(ec2.collect(ctx))
    assert set(got) == {"web-1", "batch-1", unnamed}  # terminated is left out; no Name tag falls back to the id
    assert (got["web-1"].health, got["web-1"].group, got["web-1"].status) == ("ok", "web", "Running · t3.small")
    assert (got["batch-1"].health, got["batch-1"].group) == ("off", None)
    assert got["web-1"].id == f"arn:aws:ec2:{REGION}:123456789012:instance/{got['web-1'].details['instance_id']}"
    assert got["web-1"].account == "dev" and got["web-1"].region == REGION


def test_alb_type_scheme_and_tags(ctx):
    ec2_client, elb = ctx.client("ec2"), ctx.client("elbv2")
    vpc = ec2_client.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    subnets = [
        ec2_client.create_subnet(VpcId=vpc, CidrBlock=f"10.0.{i}.0/24", AvailabilityZone=f"{REGION}{az}")["Subnet"][
            "SubnetId"
        ]
        for i, az in enumerate("ab")
    ]
    elb.create_load_balancer(Name="public", Subnets=subnets, Scheme="internet-facing", Tags=tags(Service="edge"))
    elb.create_load_balancer(Name="inner", Subnets=subnets, Scheme="internal", Type="network")

    got = by_name(alb.collect(ctx))
    assert (got["public"].type, got["public"].group, got["public"].details["scheme"]) == (
        "alb",
        "edge",
        "internet-facing",
    )
    assert (got["inner"].type, got["inner"].group, got["inner"].details["scheme"]) == ("nlb", None, "internal")
    assert got["public"].status == "Active · internet-facing"
    assert got["public"].id.startswith("arn:aws:elasticloadbalancing:")


def test_ecs_services_across_clusters_and_batches(ctx):
    client = ctx.client("ecs")
    client.register_task_definition(family="app", containerDefinitions=[{"name": "app", "image": "x", "memory": 64}])
    for cluster, count in (("main", 12), ("jobs", 1)):  # 12 services: more than one describe_services batch
        client.create_cluster(clusterName=cluster)
        for i in range(count):
            client.create_service(
                cluster=cluster,
                serviceName=f"{cluster}-{i}",
                taskDefinition="app",
                desiredCount=0 if i == 0 else 2,
                tags=[{"key": "Service", "value": cluster}],
            )

    got = by_name(ecs.collect(ctx))
    assert len(got) == 13
    assert (got["main-0"].health, got["main-0"].status) == ("off", "0 of 0 tasks running")
    assert got["main-5"].status.endswith("of 2 tasks running")
    assert (got["jobs-0"].group, got["jobs-0"].details["cluster"]) == ("jobs", "jobs")


@pytest.mark.parametrize(
    ("running", "desired", "health"), [(2, 2, "ok"), (3, 2, "ok"), (1, 2, "warn"), (0, 2, "bad"), (0, 0, "off")]
)
def test_ecs_health(running, desired, health):
    assert ecs._health(running, desired) == health


def test_rds_instances(ctx):
    ctx.client("rds").create_db_instance(
        DBInstanceIdentifier="orders-db",
        DBInstanceClass="db.t3.micro",
        Engine="postgres",
        EngineVersion="16.3",
        MasterUsername="admin",
        MasterUserPassword="not-a-real-password",
        AllocatedStorage=20,
        Tags=tags(Service="orders"),
    )
    (db,) = rds.collect(ctx).resources
    assert (db.name, db.type, db.group, db.health) == ("orders-db", "rds", "orders", "ok")
    assert db.status == "Available · postgres 16.3 · db.t3.micro"


@pytest.mark.parametrize(
    ("status", "health"), [("available", "ok"), ("stopped", "off"), ("failed", "bad"), ("backing-up", "warn")]
)
def test_rds_health(status, health):
    assert rds._health(status) == health


def test_sqs_queues_depth_tags_and_dead_letter(ctx):
    client = ctx.client("sqs")
    dlq = client.create_queue(QueueName="jobs-dlq")["QueueUrl"]
    dlq_arn = client.get_queue_attributes(QueueUrl=dlq, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    jobs = client.create_queue(
        QueueName="jobs",
        tags={"Service": "worker"},
        Attributes={"RedrivePolicy": f'{{"deadLetterTargetArn": "{dlq_arn}", "maxReceiveCount": "3"}}'},
    )["QueueUrl"]
    client.send_message(QueueUrl=jobs, MessageBody="a")
    client.send_message(QueueUrl=jobs, MessageBody="b")

    got = by_name(sqs.collect(ctx))
    assert (got["jobs"].status, got["jobs"].group, got["jobs"].details["dead_letter_queue"]) == (
        "2 messages waiting",
        "worker",
        dlq_arn,
    )
    assert (got["jobs-dlq"].status, got["jobs-dlq"].group, got["jobs-dlq"].id) == ("Empty", None, dlq_arn)


def test_sqs_region_without_queues(ctx):
    assert sqs.collect(ctx).resources == []


CFG = config.Config(group_by_tag="Service", accounts=[config.Account(name="dev", regions=[REGION])])


def access_denied(_ctx):
    raise ClientError({"Error": {"Code": "AccessDenied", "Message": "not allowed"}}, "DescribeSomething")


def test_collect_once_reads_every_service(ctx):
    ctx.client("sqs").create_queue(QueueName="q")
    ctx.client("ecs").create_cluster(clusterName="empty")
    snapshot = collect.collect_once(CFG)
    assert [r.name for r in snapshot.resources] == ["q"]
    assert (snapshot.demo, snapshot.group_by_tag, snapshot.errors) == (False, "Service", [])


def test_one_failing_collector_is_recorded_and_the_rest_still_run(ctx, monkeypatch):
    ctx.client("sqs").create_queue(QueueName="q")
    monkeypatch.setitem(COLLECTORS, "rds", access_denied)
    snapshot = collect.collect_once(CFG)
    assert [r.name for r in snapshot.resources] == ["q"]
    assert len(snapshot.errors) == 1 and snapshot.errors[0].startswith(f"dev {REGION} rds: ")


def test_nothing_collected_is_a_failure_so_the_last_snapshot_is_kept(ctx, monkeypatch):
    for name in list(COLLECTORS):
        monkeypatch.setitem(COLLECTORS, name, access_denied)
    with pytest.raises(collect.CollectionFailed, match="AccessDenied"):
        collect.collect_once(CFG)
