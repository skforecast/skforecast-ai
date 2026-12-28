################################################################################
#                                  __main__                                    #
#                                                                              #
# Entry point of the `skforecast-ai` command and of `python -m skforecast_ai`  #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from ._macos_libomp import relaunch_with_libomp


def main() -> None:
    """
    Run the CLI, relaunched first on macOS so LightGBM finds libomp.

    Returns
    -------
    None
    """

    relaunch_with_libomp()
    # After the relaunch, which would pay this import twice.
    from .cli import app

    app(prog_name="skforecast-ai")


if __name__ == "__main__":
    main()
