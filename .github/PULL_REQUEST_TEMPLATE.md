## Summary

Briefly describe what this PR changes and why.

## Related Issue

Link to the issue this addresses, if any.

## Type of Change

- [ ] Bug fix
- [ ] Feature
- [ ] Documentation
- [ ] Refactor / cleanup
- [ ] Security

## Testing

- [ ] Backend: `ruff check .` and `ruff format --check .` pass
- [ ] Backend: `pytest -v -m "not postgres"` passes
- [ ] Frontend: `npm run lint` passes
- [ ] Frontend: `npm run typecheck` passes
- [ ] Frontend: `npm test` passes
- [ ] Frontend: `npm run build` passes

## Checklist

- [ ] No `eval`/`exec` or unsafe regex introduced
- [ ] No secrets committed
- [ ] Owner-scoped access and RBAC preserved
- [ ] HttpOnly cookie session handling preserved
- [ ] Regression test added (for bug fixes/features)
- [ ] Documentation updated (if user-facing)
