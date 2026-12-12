from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from . import storage
from .auth import login_required
from .models import Statement, User, db
from .processing import UploadError, delete_statement, process_statement, store_upload
from .views import audit, can_access

bp = Blueprint("statements", __name__, url_prefix="/extratos")

MAX_FILES_PER_UPLOAD = 10


def handle_upload(owner: User) -> list[Statement]:
    """Recebe um ou mais arquivos do formulário e processa cada um."""
    files = [f for f in request.files.getlist("arquivos") if f and f.filename][:MAX_FILES_PER_UPLOAD]
    if not files:
        flash("Escolha pelo menos um arquivo.")
        return []
    kind = request.form.get("tipo", "conta")
    password = request.form.get("senha") or None
    created = []
    for f in files:
        data = f.read()
        try:
            stmt = store_upload(owner, g.user, f.filename, data, kind)
        except UploadError as exc:
            flash(str(exc))
            continue
        process_statement(stmt, data, password)
        db.session.commit()
        created.append(stmt)
    for stmt in created:
        if stmt.status == "processado":
            msg = f"{stmt.original_filename}: {stmt.tx_count} lançamentos lidos."
            if stmt.duplicates_skipped:
                msg += f" {stmt.duplicates_skipped} já estavam em outro extrato e foram ignorados."
            flash(msg)
        else:
            flash(f"{stmt.original_filename}: {stmt.error}")
    return created


def get_statement(statement_id) -> Statement:
    stmt = db.session.get(Statement, statement_id)
    if not stmt or not can_access(stmt.user_id):
        abort(404)
    return stmt


def back_to(stmt: Statement) -> str:
    if g.user.id != stmt.user_id:
        return url_for("consultant.client", user_id=stmt.user_id)
    return url_for("statements.index")


@bp.get("")
@login_required
def index():
    return render_template("extratos.html", owner=g.user, statements=g.user.statements,
                           upload_url=url_for("statements.upload"))


@bp.post("")
@login_required
def upload():
    created = handle_upload(g.user)
    if len(created) == 1 and created[0].status != "processado":
        return redirect(url_for("statements.detail", statement_id=created[0].id))
    return redirect(url_for("statements.index"))


@bp.get("/<uuid:statement_id>")
@login_required
def detail(statement_id):
    stmt = get_statement(statement_id)
    return render_template("extrato.html", stmt=stmt, back=back_to(stmt))


@bp.post("/<uuid:statement_id>/reprocessar")
@login_required
def reprocess(statement_id):
    stmt = get_statement(statement_id)
    if request.form.get("tipo") in {"conta", "cartao"}:
        stmt.kind = request.form["tipo"]
    process_statement(stmt, password=request.form.get("senha") or None)
    db.session.commit()
    if stmt.status == "processado":
        flash(f"Pronto: {stmt.tx_count} lançamentos lidos.")
    return redirect(url_for("statements.detail", statement_id=stmt.id))


@bp.get("/<uuid:statement_id>/arquivo")
@login_required
def download(statement_id):
    stmt = get_statement(statement_id)
    owner = db.session.get(User, stmt.user_id)
    audit(owner, "baixar_extrato", stmt.original_filename)
    data = storage.load(stmt.storage_key)
    safe_name = stmt.original_filename.replace('"', "")
    return Response(data, mimetype="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe_name}"'})


@bp.post("/<uuid:statement_id>/apagar")
@login_required
def delete(statement_id):
    stmt = get_statement(statement_id)
    target = back_to(stmt)
    name = stmt.original_filename
    delete_statement(stmt)
    db.session.commit()
    flash(f"{name} e os lançamentos dele foram apagados.")
    return redirect(target)
