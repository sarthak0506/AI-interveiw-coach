import { reportUnauthorized, SESSION_EXPIRED_MESSAGE } from "../api/client";

const CONNECT_ERROR = "Couldn't connect to the interview. Check that the app is running and try again.";

export async function connectErrorMessage(error) {
  const response = error instanceof Response ? error : error?.response instanceof Response ? error.response : null;
  if ((response?.status ?? error?.status) === 401) {
    // The saved sign-in was rejected: sign out so the student can sign in again.
    reportUnauthorized();
    return SESSION_EXPIRED_MESSAGE;
  }
  if (response) {
    const data = await response.clone().json().catch(() => null);
    if (data?.detail) return data.detail;
  }
  if (typeof error?.message === "string" && error.message.includes("Interview setup took longer")) return error.message;
  if (error?.status === 409 && /previous connection is still closing/i.test(error?.message || "")) return error.message;
  if (error?.status === 409) return "This interview is already open. Close the other interview tab, then try again.";
  if (typeof error?.message === "string" && /already open|Another live interview|previous connection is still closing/i.test(error.message)) return error.message;
  return CONNECT_ERROR;
}
