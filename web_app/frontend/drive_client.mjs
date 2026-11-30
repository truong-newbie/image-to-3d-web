export const DRIVE_FOLDER_ID = "1-xk7EOsu9Najo4EmppgutwuS9OzPJ1pm";
export const DRIVE_FOLDER_URL = `https://drive.google.com/drive/folders/${DRIVE_FOLDER_ID}`;
const DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file";
const DRIVE_API = "https://www.googleapis.com/drive/v3";
const TOKEN_EXPIRY_MARGIN_MS = 60000;
let cachedToken = null;
let selectAccountNextTime = false;

export function validGoogleClientId(value) {
  return /^[^\s]+\.apps\.googleusercontent\.com$/.test(value || "");
}

export function requestDriveToken(clientId) {
  if (!validGoogleClientId(clientId)) {
    throw new Error("Hãy nhập Google OAuth Client ID hợp lệ trong phần cấu hình Drive.");
  }
  if (cachedToken?.clientId === clientId && cachedToken.expiresAt > Date.now() + TOKEN_EXPIRY_MARGIN_MS) {
    return Promise.resolve(cachedToken.value);
  }
  const oauth = globalThis.google?.accounts?.oauth2;
  if (!oauth) {
    throw new Error("Chưa tải được đăng nhập Google. Kiểm tra mạng rồi thử lại.");
  }
  return new Promise((resolve, reject) => {
    let settled = false;
    const finish = (value, error) => {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      if (error) reject(error);
      else resolve(value);
    };
    const timeout = setTimeout(() => finish(null, new Error("Hết thời gian đăng nhập Google. Hãy thử lại.")), 120000);
    const client = oauth.initTokenClient({
      client_id: clientId,
      scope: DRIVE_SCOPE,
      callback: (response) => {
        if (response.error || !response.access_token) {
          finish(null, new Error(response.error_description || "Google không cấp quyền Drive."));
          return;
        }
        cachedToken = {
          clientId,
          value: response.access_token,
          expiresAt: Date.now() + Math.max(0, Number(response.expires_in) || 0) * 1000,
        };
        selectAccountNextTime = false;
        finish(response.access_token);
      },
      error_callback: (error) => finish(null, new Error(error.message || "Đã đóng cửa sổ đăng nhập Google.")),
    });
    // The popup must be opened directly from the user's button click.
    client.requestAccessToken({ prompt: selectAccountNextTime ? "select_account" : "" });
  });
}

export function clearDriveToken({ selectAccount = false } = {}) {
  cachedToken = null;
  selectAccountNextTime = selectAccount;
}

async function driveJson(response, fallback) {
  if (response.ok) return response.json();
  const body = await response.json().catch(() => ({}));
  const error = new Error(body.error?.message || `${fallback} (HTTP ${response.status}).`);
  error.status = response.status;
  throw error;
}

export async function uploadStlToDrive(blob, filename, token, { fetchImpl = (...args) => globalThis.fetch(...args), folderId = DRIVE_FOLDER_ID } = {}) {
  if (!blob?.size) throw new Error("Không có mô hình STL để tải lên.");
  const name = `${String(filename || "hien-vat-3d").replace(/[\\/]/g, "-").replace(/\.stl$/i, "").trim() || "hien-vat-3d"}.stl`;
  const metadata = { name, mimeType: "model/stl", parents: [folderId] };
  const init = await fetchImpl("https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id,name,parents,webViewLink", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json; charset=UTF-8",
      "X-Upload-Content-Type": "model/stl",
      "X-Upload-Content-Length": String(blob.size),
    },
    body: JSON.stringify(metadata),
  });
  if (!init.ok) await driveJson(init, "Không tạo được file trong thư mục Drive");
  const location = init.headers.get("Location");
  if (!location || new URL(location).hostname !== "www.googleapis.com") {
    throw new Error("Google Drive không trả về địa chỉ tải lên hợp lệ.");
  }
  const uploaded = await driveJson(await fetchImpl(location, {
    method: "PUT",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "model/stl" },
    body: blob,
  }), "Không tải được mô hình lên Drive");
  if (!uploaded.id || !uploaded.parents?.includes(folderId)) {
    throw new Error("Không xác nhận được file trong đúng thư mục Drive.");
  }
  const fileUrl = uploaded.webViewLink || `https://drive.google.com/file/d/${encodeURIComponent(uploaded.id)}/view`;
  try {
    await driveJson(await fetchImpl(`${DRIVE_API}/files/${encodeURIComponent(uploaded.id)}/permissions?fields=id`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify({ type: "anyone", role: "reader", allowFileDiscovery: false }),
    }), "Không bật được quyền xem bằng link");
  } catch (error) {
    error.fileUrl = fileUrl;
    throw error;
  }
  return { id: uploaded.id, name: uploaded.name || name, url: fileUrl };
}
