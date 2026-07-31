"""Cluster placement group construct for EFA colocation."""

from constructs import Construct
from aws_cdk import aws_ec2 as ec2


class ClusterPlacementGroup(Construct):
    """Creates an EC2 cluster placement group for minimal inter-node latency."""

    def __init__(self, scope: Construct, id: str) -> None:
        super().__init__(scope, id)

        self.placement_group = ec2.CfnPlacementGroup(
            self,
            "PlacementGroup",
            strategy="cluster",
        )

    @property
    def group_name(self) -> str:
        """The placement group name (Ref)."""
        return self.placement_group.ref
