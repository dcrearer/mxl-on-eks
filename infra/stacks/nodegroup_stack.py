"""Managed node group stack with EFA interfaces and cluster placement group.

Why eks.Nodegroup instead of cluster.add_nodegroup_capacity()?
--------------------------------------------------------------
add_nodegroup_capacity() creates the CfnNodegroup resource inside the
*cluster's* stack. When the launch template lives in a separate stack,
CDK generates a cross-stack reference from EksClusterStack back to
NodegroupStack (to resolve the launch template ID). Combined with the
explicit NodegroupStack → EksClusterStack dependency, this creates a
dependency cycle.

Using eks.Nodegroup directly creates the resource in *this* stack,
keeping all cross-stack references unidirectional:
  NodegroupStack → EksClusterStack (cluster name, role ARN)
"""

from constructs import Construct
from aws_cdk import Stack, aws_ec2 as ec2, aws_eks as eks, aws_iam as iam

from cdkconstructs.placement_group import ClusterPlacementGroup
from cdkconstructs.efa_launch_template import EfaLaunchTemplate


class NodegroupStack(Stack):
    """Managed node group in a cluster placement group with EFA interfaces.

    All nodes are placed in a single AZ (enforced by subnet selection)
    within a cluster placement group for minimal network latency.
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

        # Security group for EFA — allows all traffic within the group
        efa_sg = ec2.SecurityGroup(
            self,
            "EfaSecurityGroup",
            vpc=vpc,
            description="Allow all intra-group traffic for EFA",
            allow_all_outbound=True,
        )
        efa_sg.add_ingress_rule(
            peer=efa_sg,
            connection=ec2.Port.all_traffic(),
            description="EFA intra-group traffic",
        )

        # Placement group
        placement = ClusterPlacementGroup(self, "Placement")

        # Launch template with EFA + placement group + cluster security group
        launch_template = EfaLaunchTemplate(
            self,
            "EfaLaunchTemplate",
            placement_group_name=placement.group_name,
            security_group=efa_sg,
            cluster_security_group=cluster.cluster_security_group,
            instance_type=instance_type,
        )

        # Select private subnets in the target AZ
        private_subnets = ec2.SubnetSelection(
            subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
            availability_zones=[availability_zone],
        )

        # Managed node group — created in THIS stack to avoid cross-stack cycles
        eks.Nodegroup(
            self,
            "EfaNodeGroup",
            cluster=cluster,
            node_role=node_role,
            ami_type=eks.NodegroupAmiType.AL2023_X86_64_STANDARD,
            min_size=min_size,
            max_size=max_size,
            desired_size=desired_size,
            subnets=private_subnets,
            launch_template_spec=eks.LaunchTemplateSpec(
                id=launch_template.launch_template_id,
                version=launch_template.latest_version_number,
            ),
            labels={
                "node.kubernetes.io/efa": "true",
                "topology.kubernetes.io/zone": availability_zone,
            },
        )
