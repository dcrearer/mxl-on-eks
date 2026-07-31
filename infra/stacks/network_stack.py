"""VPC stack with subnets in two AZs (EKS control plane requirement).

EKS requires subnets in at least 2 AZs for control plane high availability.
Node groups are restricted to a single AZ separately via subnet selection.
"""

from constructs import Construct
from aws_cdk import Stack, aws_ec2 as ec2


class NetworkStack(Stack):
    """VPC with public and private subnets in two Availability Zones.

    The EKS control plane requires subnets in at least 2 AZs.
    Worker nodes are pinned to a single AZ via the node group's
    subnet selection in NodegroupStack.
    """

    def __init__(
        self,
        scope: Construct,
        id: str,
        *,
        availability_zone: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, id, **kwargs)

        # Store the primary AZ for node placement
        self.availability_zone = availability_zone

        self.vpc = ec2.Vpc(
            self,
            "Vpc",
            max_azs=2,
            nat_gateways=1,
            nat_gateway_subnets=ec2.SubnetSelection(
                availability_zones=[availability_zone],
                subnet_type=ec2.SubnetType.PUBLIC,
            ),
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="Public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                ),
                ec2.SubnetConfiguration(
                    name="Private",
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                    cidr_mask=24,
                ),
            ],
        )
