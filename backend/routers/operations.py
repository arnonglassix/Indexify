"""Operations, search quality and configuration history for authorized tenants."""
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field
from ..services import operations_service, search_quality, configuration_history

router = APIRouter(tags=['Operations and Quality'])

@router.get('/v1/admin/operations')
@router.get('/v1/admin/companies/{company_id}/operations')
def operations(request: Request, company_id: str = ''):
    return operations_service.overview(request.state.company_id or '')

QUALITY = '/v1/admin/companies/{company_id}/search-quality'


def _may_use_ai(request: Request) -> bool:
    """AI checks spend the company's model quota, so they are for its administrators."""
    principal = getattr(request.state, 'principal', None)
    return bool(principal and principal.role in {'super_admin', 'company_admin'})


def _require_ai(request: Request, company_id: str) -> None:
    from ..services import ai_text
    if not _may_use_ai(request):
        raise HTTPException(403, 'Checking AI answers requires a company administrator')
    if not ai_text.available(company_id):
        raise HTTPException(400, 'Connect an AI model for this company first')


@router.get(QUALITY)
def quality(request: Request, company_id: str):
    from ..services import ai_text, quality_ai, quality_jobs, search_eval
    return {'ok': True, 'metrics': search_quality.summary(company_id),
            'cases': search_quality.cases(company_id), 'runs': search_quality.runs(company_id),
            'job': quality_jobs.status(company_id), 'limit': search_quality.MAX_CASES,
            'pass_score': search_quality.PASS_SCORE,
            'ai': {'available': ai_text.available(company_id), 'allowed': _may_use_ai(request),
                   'default_prompt': quality_ai.DEFAULT_AGENT_PROMPT},
            # Checks run after each publish against the company's own pages (search_eval).
            'content_checks': search_eval.history(company_id, 10)}

class SearchExample(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    expected: str = Field(min_length=1, max_length=1000)
    answer: str = Field(default='', max_length=2000)
    origin: str = Field(default='manual', max_length=20)

@router.post(QUALITY + '/cases')
def save_case(company_id: str, payload: SearchExample):
    if not payload.query.strip() or not payload.expected.strip():
        raise HTTPException(400, 'Query and expected product are required')
    try: return {'ok': True, 'cases': search_quality.add_case(company_id, payload.query, payload.expected, payload.answer, payload.origin)}
    except ValueError as exc: raise HTTPException(400, str(exc))

@router.put(QUALITY + '/cases/{case_id}')
def update_case(company_id: str, case_id: str, payload: SearchExample):
    try: return {'ok': True, 'cases': search_quality.update_case(company_id, case_id, payload.query, payload.expected, payload.answer)}
    except KeyError: raise HTTPException(404, 'Test question not found')
    except ValueError as exc: raise HTTPException(400, str(exc))

@router.delete(QUALITY + '/cases/{case_id}')
def delete_case(company_id: str, case_id: str):
    search_quality.delete_case(company_id, case_id)
    return {'ok': True}

class ImportedCases(BaseModel):
    text: str = Field(min_length=1, max_length=2_000_000)

@router.post(QUALITY + '/cases/import')
def import_cases(company_id: str, payload: ImportedCases):
    try: return {'ok': True, **search_quality.import_text(company_id, payload.text)}
    except ValueError as exc: raise HTTPException(400, str(exc))

class SuggestRequest(BaseModel):
    count: int = Field(default=10, ge=1, le=20)
    use_ai: bool = True

@router.post(QUALITY + '/suggest')
def suggest_cases(request: Request, company_id: str, payload: SuggestRequest):
    from ..services import ai_text, quality_ai
    use_ai = payload.use_ai and _may_use_ai(request) and ai_text.available(company_id)
    try: return {'ok': True, **quality_ai.suggest(company_id, payload.count, use_ai=use_ai)}
    except RuntimeError as exc: raise HTTPException(503, 'The search database is unavailable') from exc

class PreviewRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    with_ai: bool = False
    agent_prompt: str = Field(default='', max_length=3000)

@router.post(QUALITY + '/preview')
def preview(request: Request, company_id: str, payload: PreviewRequest):
    if payload.with_ai:
        _require_ai(request, company_id)
    try: return {'ok': True, **search_quality.preview(company_id, payload.query, with_ai=payload.with_ai, agent_prompt=payload.agent_prompt)}
    except ValueError as exc: raise HTTPException(400, str(exc))

@router.post(QUALITY + '/evaluate')
def evaluate(company_id: str):
    try: return {'ok': True, 'run': search_quality.evaluate(company_id)}
    except ValueError as exc: raise HTTPException(400, str(exc))

class RunRequest(BaseModel):
    with_ai: bool = False
    agent_prompt: str = Field(default='', max_length=3000)

@router.post(QUALITY + '/runs')
def start_run(request: Request, company_id: str, payload: RunRequest):
    from ..services import quality_jobs
    if payload.with_ai:
        _require_ai(request, company_id)
    try: return {'ok': True, 'job': quality_jobs.start(company_id, with_ai=payload.with_ai, agent_prompt=payload.agent_prompt)}
    except ValueError as exc: raise HTTPException(400, str(exc))
    except RuntimeError as exc: raise HTTPException(409, str(exc))

@router.get(QUALITY + '/runs/current')
def current_run(company_id: str):
    from ..services import quality_jobs
    return {'ok': True, 'job': quality_jobs.status(company_id)}

@router.post(QUALITY + '/runs/cancel')
def cancel_run(company_id: str):
    from ..services import quality_jobs
    return {'ok': True, 'job': quality_jobs.cancel(company_id)}

@router.get(QUALITY + '/runs/{run_id}')
def run_detail(company_id: str, run_id: str):
    try: return {'ok': True, 'run': search_quality.run(company_id, run_id)}
    except KeyError: raise HTTPException(404, 'Quality check not found')

@router.get('/v1/admin/companies/{company_id}/history')
def history(company_id: str):
    return {'ok': True, 'items': configuration_history.history(company_id)}

@router.get('/v1/admin/companies/{company_id}/history/{revision_id}')
def revision(company_id: str, revision_id: str):
    try: return {'ok': True, **configuration_history.detail(company_id, revision_id)}
    except KeyError: raise HTTPException(404, 'Revision not found')

class RestoreSettings(BaseModel):
    target: str = Field(pattern='^(before|after)$')
    expected_hash: str = Field(pattern='^[a-f0-9]{64}$')

@router.post('/v1/admin/companies/{company_id}/history/{revision_id}/restore')
def restore(company_id: str, revision_id: str, payload: RestoreSettings):
    try: return configuration_history.restore(company_id, revision_id, payload.target, payload.expected_hash)
    except KeyError: raise HTTPException(404, 'Revision not found')
    except ValueError as exc: raise HTTPException(400, str(exc))
    except RuntimeError as exc: raise HTTPException(409, str(exc))
