"""Each collector against moto's in-memory AWS: no network, no real account."""

import pytest
from botocore.exceptions import ClientError

from infraglance import collect, config, links
from infraglance.collectors import COLLECTORS, Facts, alb, ec2, ecs, rds, sqs

REGION = "us-east-1"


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
    assert snapshot.incomplete == []


def test_one_failing_collector_is_recorded_and_the_rest_still_run(ctx, monkeypatch):
    ctx.client("sqs").create_queue(QueueName="q")
    monkeypatch.setitem(COLLECTORS, "rds", access_denied)
    snapshot = collect.collect_once(CFG)
    assert [r.name for r in snapshot.resources] == ["q"]
    assert len(snapshot.errors) == 1 and snapshot.errors[0].startswith(f"dev {REGION} rds: ")
    assert snapshot.incomplete == ["dev"]  # so the day's history is not taken from this run


def test_nothing_collected_is_a_failure_so_the_last_snapshot_is_kept(ctx, monkeypatch):
    for name in list(COLLECTORS):
        monkeypatch.setitem(COLLECTORS, name, access_denied)
    with pytest.raises(collect.CollectionFailed, match="AccessDenied"):
        collect.collect_once(CFG)


# ---- connections


def network(ctx):
    ec2_client = ctx.client("ec2")
    vpc = ec2_client.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    subnets = [
        ec2_client.create_subnet(VpcId=vpc, CidrBlock=f"10.0.{i}.0/24", AvailabilityZone=f"{REGION}{az}")["Subnet"][
            "SubnetId"
        ]
        for i, az in enumerate("ab")
    ]
    return vpc, subnets


def balancer_with_target_group(ctx, vpc, subnets, name):
    """A load balancer whose listener forwards to a new target group. Returns both ARNs."""
    elb = ctx.client("elbv2")
    lb = elb.create_load_balancer(Name=name, Subnets=subnets)["LoadBalancers"][0]["LoadBalancerArn"]
    tg = elb.create_target_group(Name=f"{name}-tg", Protocol="HTTP", Port=80, VpcId=vpc, TargetType="instance")[
        "TargetGroups"
    ][0]["TargetGroupArn"]
    elb.create_listener(
        LoadBalancerArn=lb, Protocol="HTTP", Port=80, DefaultActions=[{"Type": "forward", "TargetGroupArn": tg}]
    )
    return lb, tg


def instance(ctx, name, **kwargs):
    made = ctx.client("ec2").run_instances(
        ImageId="ami-12345678",
        InstanceType="t3.small",
        MinCount=1,
        MaxCount=1,
        TagSpecifications=[{"ResourceType": "instance", "Tags": tags(Name=name)}],
        **kwargs,
    )
    return made["Instances"][0]["InstanceId"]


def named_links(snapshot):
    name = {r.id: r.name for r in snapshot.resources}
    return {(name[c.source], name[c.target], c.label, c.inferred) for c in snapshot.connections}


def test_load_balancer_links_to_ecs_services_and_to_plain_instances(ctx):
    vpc, subnets = network(ctx)
    _, api_tg = balancer_with_target_group(ctx, vpc, subnets, "api-lb")
    _, vm_tg = balancer_with_target_group(ctx, vpc, subnets, "vm-lb")
    elb, ecs_client = ctx.client("elbv2"), ctx.client("ecs")

    # api-lb fronts an ECS service; the node its tasks run on is registered too, and must not be linked.
    node = instance(ctx, "node")
    elb.register_targets(TargetGroupArn=api_tg, Targets=[{"Id": node}])
    ecs_client.create_cluster(clusterName="main")
    ecs_client.register_task_definition(
        family="api", containerDefinitions=[{"name": "api", "image": "x", "memory": 64}]
    )
    ecs_client.create_service(
        cluster="main",
        serviceName="api",
        taskDefinition="api",
        desiredCount=1,
        loadBalancers=[{"targetGroupArn": api_tg, "containerName": "api", "containerPort": 80}],
    )
    # vm-lb fronts a plain instance.
    elb.register_targets(TargetGroupArn=vm_tg, Targets=[{"Id": instance(ctx, "vm")}])
    # A target group no load balancer forwards to links nothing.
    elb.create_target_group(Name="orphan", Protocol="HTTP", Port=80, VpcId=vpc, TargetType="instance")

    assert named_links(collect.collect_once(CFG)) == {
        ("api-lb", "api", "routes traffic to", False),
        ("vm-lb", "vm", "routes traffic to", False),
    }


def test_security_group_links_only_follow_group_rules_on_the_database_port(ctx):
    vpc, _ = network(ctx)
    ec2_client = ctx.client("ec2")

    def group(name):
        return ec2_client.create_security_group(GroupName=name, Description=name, VpcId=vpc)["GroupId"]

    app, other, wrong_port, db = group("app"), group("other"), group("wrong-port"), group("db")

    def allow(source, port):
        rule = {"IpProtocol": "tcp", "FromPort": port, "ToPort": port, "UserIdGroupPairs": [{"GroupId": source}]}
        ec2_client.authorize_security_group_ingress(GroupId=db, IpPermissions=[rule])

    allow(app, 5432)
    allow(wrong_port, 22)
    ec2_client.authorize_security_group_ingress(  # an address range names nobody, so it is not followed
        GroupId=db,
        IpPermissions=[
            {"IpProtocol": "tcp", "FromPort": 5432, "ToPort": 5432, "IpRanges": [{"CidrIp": "10.0.0.0/16"}]}
        ],
    )
    for name, sg in (("app-vm", app), ("other-vm", other), ("ssh-vm", wrong_port)):
        instance(ctx, name, SecurityGroupIds=[sg])
    ctx.client("rds").create_db_instance(
        DBInstanceIdentifier="shop-db",
        DBInstanceClass="db.t3.micro",
        Engine="postgres",
        MasterUsername="admin",
        MasterUserPassword="not-a-real-password",
        AllocatedStorage=20,
        Port=5432,
        VpcSecurityGroupIds=[db],
    )

    assert named_links(collect.collect_once(CFG)) == {("app-vm", "shop-db", "allowed to connect on port 5432", True)}


def test_no_databases_means_no_security_group_lookup(ctx):
    assert links.security_groups(ctx, Facts()) == []


def test_queue_links_to_its_dead_letter_queue_and_dangling_links_are_dropped(ctx):
    client = ctx.client("sqs")

    def queue(name, dead_letter_arn=None):
        attributes = (
            {"RedrivePolicy": f'{{"deadLetterTargetArn": "{dead_letter_arn}", "maxReceiveCount": "3"}}'}
            if dead_letter_arn
            else {}
        )
        url = client.create_queue(QueueName=name, Attributes=attributes)["QueueUrl"]
        return client.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]

    queue("jobs", queue("jobs-dlq"))
    elsewhere = queue("gone-dlq")
    queue("orphan", elsewhere)
    client.delete_queue(QueueUrl=client.get_queue_url(QueueName="gone-dlq")["QueueUrl"])  # its target no longer exists

    assert named_links(collect.collect_once(CFG)) == {("jobs", "jobs-dlq", "failed messages go to", False)}


def test_a_failing_linker_is_recorded_and_resources_are_kept(ctx, monkeypatch):
    ctx.client("sqs").create_queue(QueueName="q")
    monkeypatch.setitem(links.LINKERS, "load balancer links", lambda _ctx, _facts: access_denied(_ctx))
    snapshot = collect.collect_once(CFG)
    assert [r.name for r in snapshot.resources] == ["q"]
    assert snapshot.errors == [snapshot.errors[0]] and "load balancer links" in snapshot.errors[0]


def test_the_group_tag_is_found_in_any_casing():
    from infraglance.collectors.base import Context

    ctx = Context("dev", "123456789012", REGION, "Service", None)

    def group(tags):
        return ctx.resource(id="i", type="ec2", name="n", health="ok", status="Running", tags=tags).group

    assert group({"service": "orders"}) == "orders"
    assert group({"SERVICE": "orders"}) == "orders"
    assert group({"service": "old", "Service": "orders"}) == "orders", "the exact key wins"
    assert group({"Service": "", "team": "shop"}) is None


# ---- when a resource was created and last changed


def test_every_type_says_when_it_was_created(ctx):
    vpc, subnets = network(ctx)
    ctx.client("elbv2").create_load_balancer(Name="public", Subnets=subnets)
    ctx.client("ec2").run_instances(ImageId="ami-12345678", InstanceType="t3.small", MinCount=1, MaxCount=1)
    ecs_client = ctx.client("ecs")
    ecs_client.register_task_definition(
        family="app", containerDefinitions=[{"name": "app", "image": "x", "memory": 64}]
    )
    ecs_client.create_cluster(clusterName="main")
    ecs_client.create_service(cluster="main", serviceName="api", taskDefinition="app", desiredCount=1)
    ctx.client("rds").create_db_instance(
        DBInstanceIdentifier="db",
        DBInstanceClass="db.t3.micro",
        Engine="postgres",
        MasterUsername="admin",
        MasterUserPassword="not-a-real-password",
        AllocatedStorage=20,
    )
    ctx.client("sqs").create_queue(QueueName="q")

    found = {r.type: r for r in collect.collect_once(CFG).resources}
    assert set(found) == {"alb", "ec2", "ecs", "rds", "sqs"}
    for type_, r in found.items():
        if type_ == "ecs":  # the stand-in AWS used by these tests leaves createdAt off a service; AWS sends it
            continue
        assert r.created_at is not None and r.created_at.utcoffset().total_seconds() == 0, type_
    # A last change only where AWS keeps a time for one.
    assert {t for t, r in found.items() if r.updated_at} == {"ec2", "ecs", "sqs"}


def test_an_instance_is_as_old_as_its_first_network_interface():
    from datetime import UTC, datetime

    made, restarted = datetime(2024, 3, 1, tzinfo=UTC), datetime(2026, 5, 1, tzinfo=UTC)
    interfaces = [
        {"Attachment": {"DeviceIndex": 1, "AttachTime": datetime(2025, 1, 1, tzinfo=UTC)}},
        {"Attachment": {"DeviceIndex": 0, "AttachTime": made}},
    ]
    assert ec2._created({"LaunchTime": restarted, "NetworkInterfaces": interfaces}) == made
    assert ec2._created({"LaunchTime": restarted}) == restarted
