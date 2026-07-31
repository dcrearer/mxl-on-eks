#!/usr/bin/env python3
import os
import aws_cdk as cdk

from config.dev import DEV_CONFIG
from stacks.network_stack import NetworkStack
from stacks.eks_cluster_stack import EksClusterStack
from stacks.nodegroup_stack import NodegroupStack
from stacks.standard_nodegroup_stack import StandardNodegroupStack

app = cdk.App()

env = cdk.Environment(
    account=os.environ["CDK_DEFAULT_ACCOUNT"],
    region="us-west-2",
)

network = NetworkStack(
    app,
    "MxlNetworkStack",
    availability_zone=DEV_CONFIG["availability_zone"],
    env=env,
)

cluster = EksClusterStack(
    app,
    "MxlEksClusterStack",
    vpc=network.vpc,
    env=env,
)
cluster.add_stack_dependency(network)

efa_enabled = app.node.try_get_context("efa_enabled") == "true"

if efa_enabled:
    nodegroup = NodegroupStack(
        app,
        "MxlNodegroupStack",
        cluster=cluster.cluster,
        node_role=cluster.node_role,
        vpc=network.vpc,
        availability_zone=DEV_CONFIG["availability_zone"],
        instance_type=DEV_CONFIG["instance_type"],
        min_size=DEV_CONFIG["min_size"],
        max_size=DEV_CONFIG["max_size"],
        desired_size=DEV_CONFIG["desired_size"],
        env=env,
    )
    nodegroup.add_stack_dependency(cluster)

standard_nodegroup = StandardNodegroupStack(
    app,
    "MxlStandardNodegroupStack",
    cluster=cluster.cluster,
    node_role=cluster.node_role,
    vpc=network.vpc,
    availability_zone=DEV_CONFIG["availability_zone"],
    instance_type=DEV_CONFIG["standard_instance_type"],
    min_size=DEV_CONFIG["standard_min_size"],
    max_size=DEV_CONFIG["standard_max_size"],
    desired_size=DEV_CONFIG["standard_desired_size"],
    env=env,
)
standard_nodegroup.add_stack_dependency(cluster)

app.synth()
