import { crc32 } from "./zip.mjs";
const decoder = new TextDecoder();

export async function readStoredZip(file) {
  const buffer = await file.arrayBuffer();
  const view = new DataView(buffer);
  const bytes = new Uint8Array(buffer);
  const entries = new Map();
  let offset = 0;
  while (offset + 30 <= bytes.length && view.getUint32(offset, true) === 0x04034b50) {
    const method = view.getUint16(offset + 8, true);
    const size = view.getUint32(offset + 18, true);
    const nameSize = view.getUint16(offset + 26, true);
    const extraSize = view.getUint16(offset + 28, true);
    if (method !== 0) throw new Error("Project ZIP cần định dạng Store do Workbench tạo.");
    const name = decoder.decode(bytes.slice(offset + 30, offset + 30 + nameSize));
    const start = offset + 30 + nameSize + extraSize;
    const end = start + size;
    if (end > bytes.length) throw new Error("Project ZIP bị hỏng.");
    if (crc32(bytes.subarray(start, end)) !== view.getUint32(offset + 14, true)) throw new Error(`CRC sai trong ${name}.`);
    entries.set(name, new Blob([bytes.slice(start, end)]));
    offset = end;
  }
  if (!entries.has("manifest.json")) throw new Error("Không tìm thấy manifest.json trong project ZIP.");
  return entries;
}
