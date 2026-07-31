"""EKS 1.35 cluster stack."""

from constructs import Construct
from aws_cdk import Stack, aws_ec2 as ec2, aws_eks as eks, aws_iam as iam
from aws_cdk.lambda_layer_kubectl_v35 import KubectlV35Layer


class EksClusterStack(Stack):
    """EKS cluster with no default capacity.

    Node groups are provisioned separately in NodegroupStack to keep
    compute concerns decoupled from the control plane.
    """

    def __init__(
        self,
        scope: Construct,
        id: str,
        *,
        vpc: ec2.IVpc,
        **kwargs,
    ) -> None:
        super().__init__(scope, id, **kwargs)

        # Cluster admin role — replace or extend as needed
        admin_role = iam.Role(
            self,
            "ClusterAdminRole",
            assumed_by=iam.AccountRootPrincipal(),
        )

        self.cluster = eks.Cluster(
            self,
            "EksCluster",
            version=eks.KubernetesVersion.V1_35,
            vpc=vpc,
            default_capacity=0,
            kubectl_layer=KubectlV35Layer(self, "KubectlLayer"),
            masters_role=admin_role,
            endpoint_access=eks.EndpointAccess.PUBLIC_AND_PRIVATE,
        )

        # Node role lives here to avoid circular dependency when CDK
        # maps it into aws-auth (which is managed in this stack).
        self.node_role = iam.Role(
            self,
            "NodeRole",
            assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonEKSWorkerNodePolicy"),
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonEC2ContainerRegistryReadOnly"),
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonEKS_CNI_Policy"),
            ],
        )
