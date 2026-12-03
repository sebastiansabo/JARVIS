"""Import database first to avoid the init-on-import circular trap when this
suite is run in isolation (see reference_jarvis_base_repository_dict_from_row_types)."""
import database  # noqa: F401
