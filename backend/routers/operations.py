"""Operations, search quality and configuration history for authorized tenants."""
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field
from ..services import operations_service, search_quality, configuration_history

router = APIRouter(tags=['Operations and Quality'])

@router.get('/v1/admin/operations')
@router.get('/v1/admin/companies/{company_id}/operations')
def operations(request: Request, company_id: str = ''):
    return operations_service.overview(request.state.company_id or '')

@router.get('/v1/admin/companies/{company_id}/search-quality')
def quality(company_id: str):
    from ..services import search_eval
    return {'ok': True, 'metrics': search_quality.summary(company_id),
            'cases': search_quality.cases(company_id), 'runs': search_quality.runs(company_id),
            # Checks run after each publish against the company's own pages (search_eval).
            'content_checks': search_eval.history(company_id, 10)}

class SearchExample(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    expected: str = Field(min_length=1, max_length=200)

@router.post('/v1/admin/companies/{company_id}/search-quality/cases')
def save_case(company_id: str, payload: SearchExample):
    if not payload.query.strip() or not payload.expected.strip():
        raise HTTPException(400, 'Query and expected product are required')
    try: return {'ok': True, 'cases': search_quality.add_case(company_id, payload.query, payload.expected)}
    except ValueError as exc: raise HTTPException(400, str(exc))

@router.delete('/v1/admin/companies/{company_id}/search-quality/cases/{case_id}')
def delete_case(company_id: str, case_id: str):
    search_quality.delete_case(company_id, case_id)
    return {'ok': True}

@router.post('/v1/admin/companies/{company_id}/search-quality/evaluate')
def evaluate(company_id: str):
    try: return {'ok': True, 'run': search_quality.evaluate(company_id)}
    except ValueError as exc: raise HTTPException(400, str(exc))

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
