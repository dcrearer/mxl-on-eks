"""Development environment configuration.

Account and region are resolved from environment variables at synth time:
  - CDK_DEFAULT_ACCOUNT (from your AWS credentials)
  - CDK_DEFAULT_REGION (from your AWS config/profile)

Override with: CDK_DEFAULT_ACCOUNT=111111111111 CDK_DEFAULT_REGION=us-west-2 uv run cdk synth
"""

DEV_CONFIG = {
    # Networking — single AZ for EFA colocation
    "availability_zone": "us-west-2a",

    # EFA Node group (cross-node fabric transport)
    "instance_type": "c6i.32xlarge",
    "min_size": 2,
    "max_size": 2,
    "desired_size": 2,

    # Standard node group (MXL Flow API — shared memory)
    "standard_instance_type": "c6i.4xlarge",
    "standard_min_size": 1,
    "standard_max_size": 2,
    "standard_desired_size": 1,
}
