"""Standard managed node group with cluster placement group (no EFA).

Used for MXL workloads that only need shared memory (Flow API)
and benefit from low inter-node latency via the placement group,
without requiring EFA interfaces.
"""

from constructs import Construct
from aws_cdk import Stack, aws_ec2 as ec2, aws_eks as eks, aws_iam as iam

from cdkconstructs.placement_group import ClusterPlacementGroup


class StandardNodegroupStack(Stack):
    """Managed node group in a cluster placement group without EFA.

    Cheaper ARM64 instances for workloads that communicate via
    shared memory on the same node (MXL Flow API).
    """

    def __init__(
        self,
        scope: Construct,
        id: str,
        *,
        cluster: eks.Cluster,
        node_role: iam.IRole,
        vpc: ec2.IVpc,
        availability_zone: str,
        instance_type: str,
        min_size: int,
        max_size: int,
        desired_size: int,
        **kwargs,
    ) -> None:
        super().__init__(scope, id, **kwargs)

        # Placement group — keeps nodes physically close for low latency
        placement = ClusterPlacementGroup(self, "Placement")

        # Launch template with placement group (no EFA)
        launch_template = ec2.CfnLaunchTemplate(
            self,
            "LaunchTemplate",
            launch_template_data=ec2.CfnLaunchTemplate.LaunchTemplateDataProperty(
                instance_type=instance_type,
                placement=ec2.CfnLaunchTemplate.PlacementProperty(
                    group_name=placement.group_name,
                ),
                tag_specifications=[
                    ec2.CfnLaunchTemplate.TagSpecificationProperty(
                        resource_type="instance",
                        tags=[{"key": "Name", "value": "mxl-standard-node"}],
                    ),
                ],
            ),
        )

        # Select private subnets in the target AZ
        private_subnets = ec2.SubnetSelection(
            subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
            availability_zones=[availability_zone],
        )

        # Managed node group
        eks.Nodegroup(
            self,
            "StandardNodeGroup",
            cluster=cluster,
            node_role=node_role,
            ami_type=eks.NodegroupAmiType.AL2023_X86_64_STANDARD,
            min_size=min_size,
            max_size=max_size,
            desired_size=desired_size,
            subnets=private_subnets,
            launch_template_spec=eks.LaunchTemplateSpec(
                id=launch_template.ref,
                version=launch_template.attr_latest_version_number,
            ),
            labels={
                "node.kubernetes.io/workload": "mxl",
                "topology.kubernetes.io/zone": availability_zone,
            },
        )
