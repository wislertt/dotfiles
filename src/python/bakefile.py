from typing import TYPE_CHECKING

from bakelib import (
    BaseFactory,
    FnoxSpace,
    LocalMarkdownTrackerFactory,
    PreCommitSpace,
    PythonSpace,
    RenovateSpace,
    SubmodulesSpace,
    ZervFlowFactory,
    ZervFlowGitHubSettingsSpace,
)

from src.python.commands.apply import ApplyMixin
from src.python.commands.bws import BwsMixin
from src.python.commands.lint import LintMixin
from src.python.commands.machine import MachineMixin
from src.python.commands.managed_content import ManagedContentMixin
from src.python.commands.private_skills import private_or_public_skills_mixin
from src.python.commands.public_skills import PublicSkillsMixin
from src.python.commands.secrets import SecretsMixin
from src.python.commands.setup_update import SetupUpdateMixin
from src.python.commands.sync import SyncMixin
from src.python.commands.tidy import TidyMixin
from src.python.core import repo

# the private mixin extends the public one, so the public type describes both
GlobalSkills = (
    PublicSkillsMixin if TYPE_CHECKING else private_or_public_skills_mixin(repo.ROOT)
)


class MyBakebook(
    SecretsMixin,
    SetupUpdateMixin,
    ApplyMixin,
    GlobalSkills,
    LintMixin,
    TidyMixin,
    SyncMixin,
    BwsMixin,
    MachineMixin,
    ManagedContentMixin,
    ZervFlowGitHubSettingsSpace,
    ZervFlowFactory,
    RenovateSpace,
    PreCommitSpace,
    FnoxSpace,
    SubmodulesSpace,
    PythonSpace,
    LocalMarkdownTrackerFactory,
    BaseFactory,
):
    bake_manage_content = True


bakebook = MyBakebook()
