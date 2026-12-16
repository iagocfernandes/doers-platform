"""Open ClickUp in the provisioned tenant's persistent Hermes desktop."""
import os
import subprocess

from tools.bot_desktop import browser, runtime
from tools.environments.local import served_profile_child_env


def main():
    # The desktop frame broker requires the launcher state to be private.
    os.umask(0o077)
    target = browser.dock_launch()
    if target is None:
        raise RuntimeError('Chromium is unavailable')
    runtime.start()
    env = served_profile_child_env(inherit_credentials=False)
    env['HOME'] = env['HERMES_REAL_HOME']
    env.update(runtime.published_env())
    subprocess.Popen(
        [*browser.dock_argv(*target), '--disable-dev-shm-usage', 'https://app.clickup.com/'],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


if __name__ == '__main__':
    main()
