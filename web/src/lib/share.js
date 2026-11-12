// Share one photo or video with the phone's own share sheet (WhatsApp, Messages, Mail, AirDrop…): the file
// itself, not a link, since Keepsake links only work for the family. Where a browser can't share files
// (most computers), it's downloaded instead.
import { toastError } from "@/lib/session.js";

const name = (item, ext) => `${item.taken_at.slice(0, 10)} ${item.id.slice(-6)}${ext}`;

export function canShareFiles() {
  try {
    return Boolean(navigator.canShare?.({ files: [new File(["x"], "x.jpg", { type: "image/jpeg" })] }));
  } catch {
    return false;
  }
}

/** The file to share or save for a photo: the playable copy of a video, otherwise the full-size preview. */
export function fileFor(item, detail) {
  const video = item.type === "video" && detail?.video_url;
  return { url: video ? detail.video_url : item.preview_url || detail?.preview_url, name: name(item, video ? ".mp4" : ".jpg") };
}

export async function sharePhoto(item, detail) {
  const { url, name: filename } = fileFor(item, detail);
  if (!url) return;
  if (!canShareFiles()) {
    download(url, filename);
    return;
  }
  try {
    const blob = await (await fetch(url, { credentials: "same-origin" })).blob();
    await navigator.share({ files: [new File([blob], filename, { type: blob.type || "image/jpeg" })] });
  } catch (err) {
    if (err?.name !== "AbortError") toastError(err); // AbortError: you closed the share sheet
  }
}

export function download(url, filename) {
  const a = Object.assign(document.createElement("a"), { href: url, download: filename, rel: "noopener" });
  document.body.append(a);
  a.click();
  a.remove();
}
