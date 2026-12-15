"""Endurecimiento de la base de datos (v1.6): el registro de auditoría no se puede alterar

En PostgreSQL, un disparador impide MODIFICAR una fila de audit_logs. Solo se permite lo que la propia base hace al
borrar un cliente o un usuario: poner client_id / admin_user_id en NULL. Así ni un error de la aplicación ni una
inyección SQL pueden reescribir la historia. (Borrar sigue siendo posible solo para la restauración de copias.)

Revision ID: 0008
Revises: 0007
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

FUNCTION = """
CREATE OR REPLACE FUNCTION phr_audit_logs_immutable() RETURNS trigger AS $$
BEGIN
  IF (NEW.id, NEW.entity_type, NEW.entity_id, NEW.action, NEW.before_data::text, NEW.after_data::text,
      NEW.ip_address, NEW.created_at)
     IS DISTINCT FROM
     (OLD.id, OLD.entity_type, OLD.entity_id, OLD.action, OLD.before_data::text, OLD.after_data::text,
      OLD.ip_address, OLD.created_at)
     OR (NEW.client_id IS NOT NULL AND NEW.client_id IS DISTINCT FROM OLD.client_id)
     OR (NEW.admin_user_id IS NOT NULL AND NEW.admin_user_id IS DISTINCT FROM OLD.admin_user_id) THEN
    RAISE EXCEPTION 'El registro de auditoría no se puede modificar' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END
$$ LANGUAGE plpgsql
"""


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(FUNCTION)
    op.execute("DROP TRIGGER IF EXISTS audit_logs_immutable ON audit_logs")
    op.execute("CREATE TRIGGER audit_logs_immutable BEFORE UPDATE ON audit_logs "
               "FOR EACH ROW EXECUTE FUNCTION phr_audit_logs_immutable()")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP TRIGGER IF EXISTS audit_logs_immutable ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS phr_audit_logs_immutable()")
