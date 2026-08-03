"""Launch template construct with EFA interfaces and cluster placement group."""

from constructs import Construct
from aws_cdk import aws_ec2 as ec2


class EfaLaunchTemplate(Construct):
    """Launch template configured with EFA network interfaces and placement group.

    This construct creates a launch template that:
    - Places instances in a cluster placement group
    - Configures the primary network interface as EFA-type
    - Attaches both the EFA security group and the EKS cluster security group
    """

    def __init__(
        self,
        scope: Construct,
        id: str,
        *,
        placement_group_name: str,
        security_group: ec2.ISecurityGroup,
        cluster_security_group: ec2.ISecurityGroup,
        instance_type: str,
    ) -> None:
        super().__init__(scope, id)

        self._instance_type = instance_type

        self.launch_template = ec2.CfnLaunchTemplate(
            self,
            "LaunchTemplate",
            launch_template_data=ec2.CfnLaunchTemplate.LaunchTemplateDataProperty(
                instance_type=instance_type,
                placement=ec2.CfnLaunchTemplate.PlacementProperty(
                    group_name=placement_group_name,
                ),
                network_interfaces=[
                    ec2.CfnLaunchTemplate.NetworkInterfaceProperty(
                        device_index=0,
                        interface_type="efa",
                        groups=[
                            security_group.security_group_id,
                            cluster_security_group.security_group_id,
                        ],
                    ),
                ],
                tag_specifications=[
                    ec2.CfnLaunchTemplate.TagSpecificationProperty(
                        resource_type="instance",
                        tags=[{"key": "Name", "value": "mxl-efa-node"}],
                    ),
                ],
            ),
        )

    @property
    def launch_template_id(self) -> str:
        """The launch template ID."""
        return self.launch_template.ref

    @property
    def latest_version_number(self) -> str:
        """The latest version number of the launch template."""
        return self.launch_template.attr_latest_version_number
