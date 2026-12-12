# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\removal_clean.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Generate a clean, device-specific removal backup (no donor template).\n\nSame restore recipe as the no-erase enroll prep (build_metadata_synth, cloud\nABSENT + device-build MCMeta): restoring it rebirths the `configurationprofiles`\ncontainer, DROPS the device\'s cloud config (→ absent, unsupervised) and preserves a\nclean MCMeta, while touching NOTHING in HomeDomain — so the device keeps its OWN\nPurpleBuddy/setup state and boots to Home, not Setup Assistant, with no donor\nresidue. This replaces the ios17plus donor template, whose donor PurpleBuddy\n(en_CN / 2023 / SetupUsingAssistant) forced Setup Assistant and whose donor\nHomeDomain residue (MCMeta 21A5277h, UserConfigurationProfiles) survived a later\nenroll restore and broke the Configurator \"Add to ABM\" scan.\n\nCloud is left ABSENT (not a populated {} / source-0 config): a PRESENT cloud config\nis consumed by Setup Assistant on the next boot and walks the device through the\nsetup panes; an absent one does not — this is why the enroll v3 device lands on\nHome. Host format only; supervision removal + landing-on-Home must be verified\non-device (never inferred from this builder).\n"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
from . import backup_base as base
from .enrollment_diagnostics import save_snapshot
from .enrollment_metadata_trial import _synth_mcmeta, build_metadata_synth, validate_metadata_trial
from .models import ErrorCode, WorkflowError
from .workflow import UnmanageWorkflow
VARIANT = 'removal-clean'
REMOVAL_VERSION = 2
def build_removal_clean(root: Path, identity: dict, password: str, *, now: datetime | None=None) -> dict:
    """Build the clean removal backup: 4 dirs + device-build MCMeta, cloud ABSENT.\n\n    Generated from the device\'s own identity — no donor template, no HomeDomain\n    writes (PurpleBuddy stays the device\'s own). Identical recipe to the enroll v3\n    prep, so a removed device lands on Home the same way the enroll prep does.\n    """
    report = build_metadata_synth(root, identity, password, now=now, include_cloud=False)
    report['variant'] = VARIANT
    report['removal_version'] = REMOVAL_VERSION
    return report
def validate_removal_clean(root: Path, identity: dict, password: str) -> dict:
    identity = base.validate_identity(identity)
    return validate_metadata_trial(root, identity, password, include_cloud=False, expected_mcmeta=_synth_mcmeta(identity['BuildVersion']))
class RemovalCleanWorkflow(UnmanageWorkflow):
    """Unmanage by restoring a GENERATED clean removal backup (no donor template).\n\n    Rebirths the configurationprofiles container and drops the cloud config (→ absent,\n    unsupervised), leaving HomeDomain (PurpleBuddy, UserConfigurationProfiles)\n    untouched, so the device keeps its own setup state with no donor residue. Accepts a\n    currently-managed/supervised device (the base preflight does not require an\n    unsupervised baseline).\n\n    Uses the base restore (preserve_settings=False → idevicebackup2 --settings,\n    RestorePreserveSettings=false), matching the enroll v3 prep EXACTLY — that is the\n    only difference that decides Home vs Setup: a v2 run with preserve_settings=True\n    (RestorePreserveSettings=true) landed the device in Setup Assistant, while the\n    identical recipe with preserve_settings=False (as enroll v3 uses) lands it on Home.\n    User data is preserved either way (no --remove; enroll v3 confirmed data intact).\n    """
    async def _validate_template_source(self, options):
        if not isinstance(options.password, str) or not options.password:
            raise WorkflowError(ErrorCode.TEMPLATE_INVALID, 'Removal clean cần mật khẩu backup')
    def _prepare_template(self, options, identity, apply_path):
        if apply_path.exists():
            raise WorkflowError(ErrorCode.INTERNAL_ERROR, 'Thư mục APPLY đã tồn tại.')
        else:
            apply_path.mkdir()
            try:
                report = build_removal_clean(apply_path / str(identity['UniqueDeviceID']), identity, options.password)
            except Exception as exc:
                raise WorkflowError(ErrorCode.TEMPLATE_INVALID, f'Không tạo được removal clean; chưa restore: {exc}') from exc
            save_snapshot(report, options.run_dir / 'removal-template.json')
