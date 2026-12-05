// F13: acceptance guard for explicit place-search results.
//
// A search response may only update the suggestion list when it is
// still the latest request AND the field still has focus. Blur,
// selection, and form submit invalidate the in-flight request
// (abort + request-id bump in PlaceInput), so a delayed response can
// never reopen the list after the user has moved on. Pure function,
// unit-tested with delayed promises in
// frontend/tests/search-guard.test.mjs.

export interface SearchResultContext {
  /** Id captured when this request was sent. */
  requestId: number
  /** Id of the most recent request (bumped on invalidate). */
  currentRequestId: number
  /** Whether focus is still inside the place field container. */
  focused: boolean
}

export function shouldAcceptSearchResult(ctx: SearchResultContext): boolean {
  return ctx.requestId === ctx.currentRequestId && ctx.focused
}
