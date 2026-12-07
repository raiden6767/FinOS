"""Record committed imports without recording raw source contents."""


def import_auditor(connection, dataset, checksum, actor_id=None):
    def write(batch_id, rows):
        connection.execute(
            "INSERT INTO admin_audit (actor_id, action, subject, detail) VALUES (?, 'dataset import', ?, ?)",
            (actor_id, dataset, f"Rows {rows}; batch {batch_id or '—'}; SHA-256 {checksum}"),
        )
    return write
