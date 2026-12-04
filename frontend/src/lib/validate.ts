// Client-side checks before upload. The backend repeats every check (it decodes the image fully);
// these exist so the user gets an instant, specific message.

export const DEFAULT_LIMITS = {
  max_bytes: 15 * 1024 * 1024,
  min_side: 480,
  max_side: 8192,
  types: ["image/png", "image/jpeg", "image/webp"],
};
export type Limits = typeof DEFAULT_LIMITS;

const EXT = /\.(png|jpe?g|webp)$/i;

export function checkFile(file: { name: string; type: string; size: number }, limits: Limits = DEFAULT_LIMITS) {
  if (file.size === 0) return "This file is empty.";
  const typeOk = limits.types.includes(file.type) || (!file.type && EXT.test(file.name));
  if (!typeOk) return `${file.name} is not a PNG, JPEG or WebP image.`;
  if (file.size > limits.max_bytes)
    return `${file.name} is ${formatBytes(file.size)}. The limit is ${formatBytes(limits.max_bytes)}.`;
  return null;
}

export function checkDimensions(w: number, h: number, limits: Limits = DEFAULT_LIMITS) {
  if (Math.min(w, h) < limits.min_side)
    return `The image is ${w} x ${h} pixels. Use a screenshot at least ${limits.min_side} pixels on its shorter side.`;
  if (Math.max(w, h) > limits.max_side) return `The image is larger than ${limits.max_side} pixels on a side.`;
  return null;
}

export function readDimensions(file: File): Promise<{ width: number; height: number }> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      resolve({ width: img.naturalWidth, height: img.naturalHeight });
      URL.revokeObjectURL(url);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error(`${file.name} could not be read as an image.`));
    };
    img.src = url;
  });
}

export function formatBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}
