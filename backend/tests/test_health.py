from botocore.exceptions import ClientError

from infraglance import collect, config, health
from infraglance.collectors import Facts, ecs
from infraglance.models import Resource

REGION = "us-east-1"
CFG = config.Config(group_by_tag="Service", accounts=[config.Account(name="dev", regions=[REGION])])


def resource(id, health="ok", type="ecs"):
    return Resource(id=id, type=type, name=id, account="dev", region=REGION, health=health, status="")


def test_worsen_only_makes_things_worse_and_keeps_every_reason():
    r = resource("a", "warn")
    health.worsen(r, "ok", "first")
    assert (r.health, r.issue) == ("warn", "first")
    health.worsen(r, "bad", "second")
    assert (r.health, r.issue) == ("bad", "first · second")


def test_worsen_leaves_a_stopped_resource_alone():
    r = resource("a", "off")
    health.worsen(r, "bad", "ignored")
    assert (r.health, r.issue) == ("off", None)


def test_target_health_marks_services_and_load_balancers():
    resources = {id: resource(id) for id in ("fine", "partly", "failing", "starting")}
    resources |= {"lb": resource("lb", type="alb"), "dead-lb": resource("dead-lb", type="alb")}
    facts = Facts(
        service_target_groups={"fine": ["tg1"], "partly": ["tg2"], "failing": ["tg3"], "starting": ["tg4"]},
        target_group_balancers={"tg1": ["lb"], "tg2": ["lb"], "tg3": ["lb", "dead-lb"], "tg4": ["lb"], "tg5": ["lb"]},
        target_states={
            "tg1": [("a", "healthy"), ("b", "healthy")],
            "tg2": [("a", "healthy"), ("b", "unhealthy"), ("c", "draining")],
            "tg3": [("a", "unhealthy")],
            "tg4": [("a", "initial")],  # not judged: still starting
            "tg5": [],  # nothing registered
        },
    )
    health.targets(resources, facts)

    assert (resources["fine"].health, resources["fine"].issue) == ("ok", None)
    assert resources["fine"].details["targets_healthy"] == "2 of 2"
    assert resources["partly"].health == "warn" and "Only 1 of 2 targets" in resources["partly"].issue
    assert (resources["failing"].health, resources["failing"].issue) == (
        "bad",
        "No healthy targets behind the load balancer",
    )
    assert (resources["starting"].health, resources["starting"].details) == ("ok", {})
    # lb: 3 groups have live targets, 1 of them has none healthy. dead-lb: its only group is failing.
    assert (resources["lb"].health, resources["lb"].issue) == ("warn", "1 of 3 target groups have no healthy target")
    assert resources["lb"].details["target_groups"] == "5 (2 healthy, 1 failing)"
    assert (resources["dead-lb"].health, resources["dead-lb"].issue) == ("bad", "No target group has a healthy target")


def test_ecs_reports_why_tasks_could_not_start():
    message = "(service api) was unable to place a task because no container instance met all of its requirements."
    message += " The reason for failure is No Container Instances were found in your cluster."
    message += " For more information, see the Troubleshooting section of the Amazon ECS Developer Guide."
    assert ecs._why({"events": [{"message": message}, {"message": "(service api) older"}]}) == (
        "Was unable to place a task because no container instance met all of its requirements. "
        "The reason for failure is No Container Instances were found in your cluster."
    )
    assert ecs._why({"events": []}) is None


def alarm(ctx, name, namespace, dimensions, firing=True):
    cloudwatch = ctx.client("cloudwatch")
    cloudwatch.put_metric_alarm(
        AlarmName=name,
        Namespace=namespace,
        MetricName="Anything",
        Dimensions=[{"Name": k, "Value": v} for k, v in dimensions.items()],
        Statistic="Average",
        Period=60,
        EvaluationPeriods=1,
        Threshold=1,
        ComparisonOperator="GreaterThanThreshold",
    )
    if firing:
        cloudwatch.set_alarm_state(AlarmName=name, StateValue="ALARM", StateReason="test")


def test_firing_alarms_attach_to_their_resource_and_the_rest_are_listed(ctx):
    ctx.client("sqs").create_queue(QueueName="jobs")
    ecs_client = ctx.client("ecs")
    ecs_client.create_cluster(clusterName="main")
    ecs_client.register_task_definition(
        family="api", containerDefinitions=[{"name": "api", "image": "x", "memory": 64}]
    )
    ecs_client.create_service(cluster="main", serviceName="api", taskDefinition="api", desiredCount=0)

    alarm(ctx, "jobs-backlog", "AWS/SQS", {"QueueName": "jobs"})
    alarm(ctx, "jobs-age", "AWS/SQS", {"QueueName": "jobs"})
    alarm(ctx, "jobs-quiet", "AWS/SQS", {"QueueName": "jobs"}, firing=False)
    alarm(ctx, "api-cpu", "AWS/ECS", {"ClusterName": "main", "ServiceName": "api"})
    alarm(ctx, "function-errors", "AWS/Lambda", {"FunctionName": "not-collected"})

    snapshot = collect.collect_once(CFG)
    by_name = {r.name: r for r in snapshot.resources}
    assert by_name["jobs"].alarms == ["jobs-age", "jobs-backlog"]
    assert (by_name["jobs"].health, by_name["jobs"].issue) == ("warn", "2 alarms firing: jobs-age, jobs-backlog")
    # The service is scaled to zero: it keeps "off", but its alarm is still listed.
    assert (by_name["api"].health, by_name["api"].alarms, by_name["api"].issue) == ("off", ["api-cpu"], None)
    assert snapshot.unmatched_alarms == ["function-errors"]


def test_alarms_that_only_drive_auto_scaling_are_not_health():
    policy = "arn:aws:autoscaling:us-east-1:123456789012:scalingPolicy:id:resource/ecs/service/main/api:policyName/x"
    topic = "arn:aws:sns:us-east-1:123456789012:alerts"
    assert health._is_scaling_signal({"AlarmActions": [policy]})
    assert not health._is_scaling_signal({"AlarmActions": [policy, topic]})  # it also notifies someone
    assert not health._is_scaling_signal({"AlarmActions": []})


def test_scaling_alarms_are_left_out_of_the_snapshot(ctx):
    ctx.client("sqs").create_queue(QueueName="jobs")
    alarm(ctx, "jobs-backlog", "AWS/SQS", {"QueueName": "jobs"})
    ctx.client("cloudwatch").put_metric_alarm(
        AlarmName="scale-in-when-quiet",
        Namespace="AWS/SQS",
        MetricName="Anything",
        Dimensions=[{"Name": "QueueName", "Value": "jobs"}],
        Statistic="Average",
        Period=60,
        EvaluationPeriods=1,
        Threshold=1,
        ComparisonOperator="LessThanThreshold",
        AlarmActions=["arn:aws:autoscaling:us-east-1:123456789012:scalingPolicy:id:resource/x:policyName/in"],
    )
    ctx.client("cloudwatch").set_alarm_state(AlarmName="scale-in-when-quiet", StateValue="ALARM", StateReason="test")

    snapshot = collect.collect_once(CFG)
    assert snapshot.resources[0].alarms == ["jobs-backlog"]
    assert snapshot.unmatched_alarms == []


def test_alarm_dimensions_are_read_from_metric_math_too():
    metric = {"Namespace": "AWS/SQS", "MetricName": "X", "Dimensions": [{"Name": "QueueName", "Value": "jobs"}]}
    assert health._dimensions({"Metrics": [{"Id": "m1", "MetricStat": {"Metric": metric}}, {"Id": "e1"}]}) == {
        "QueueName": "jobs"
    }


def test_messages_in_a_dead_letter_queue_degrade_it(ctx):
    client = ctx.client("sqs")
    dlq = client.create_queue(QueueName="jobs-dlq")["QueueUrl"]
    arn = client.get_queue_attributes(QueueUrl=dlq, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    policy = f'{{"deadLetterTargetArn": "{arn}", "maxReceiveCount": "3"}}'
    jobs = client.create_queue(QueueName="jobs", Attributes={"RedrivePolicy": policy})["QueueUrl"]
    client.send_message(QueueUrl=jobs, MessageBody="waiting is normal for an ordinary queue")
    client.send_message(QueueUrl=dlq, MessageBody="failed")

    by_name = {r.name: r for r in collect.collect_once(CFG).resources}
    assert (by_name["jobs"].health, by_name["jobs"].issue) == ("ok", None)
    assert (by_name["jobs-dlq"].health, by_name["jobs-dlq"].issue) == (
        "warn",
        "1 message failed and landed in this dead-letter queue",
    )


def test_failing_alarm_lookup_is_recorded_and_resources_are_kept(ctx, monkeypatch):
    def denied(*_):
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "DescribeAlarms")

    ctx.client("sqs").create_queue(QueueName="q")
    monkeypatch.setattr(health, "alarms", denied)
    snapshot = collect.collect_once(CFG)
    assert [r.name for r in snapshot.resources] == ["q"]
    assert len(snapshot.errors) == 1 and f"dev {REGION} alarms: " in snapshot.errors[0]
