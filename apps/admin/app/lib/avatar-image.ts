const MAX_SOURCE_FILE_BYTES = 8 * 1024 * 1024;
const MAX_AVATAR_DATA_URL_LENGTH = 380_000;
const AVATAR_FILE_TYPES = ["image/png", "image/jpeg", "image/webp"];

/** Create the compact square JPEG data URL accepted by the user APIs. */
export function toAvatarDataUrl(file: File): Promise<string> {
  if (!AVATAR_FILE_TYPES.includes(file.type)) {
    return Promise.reject(new Error("فقط تصویر PNG، JPG یا WebP قابل انتخاب است."));
  }
  if (file.size === 0 || file.size > MAX_SOURCE_FILE_BYTES) {
    return Promise.reject(new Error("حجم تصویر باید کمتر از ۸ مگابایت باشد."));
  }

  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("خواندن تصویر ناموفق بود."));
    reader.onload = () => {
      if (typeof reader.result !== "string") {
        reject(new Error("خواندن تصویر ناموفق بود."));
        return;
      }

      const image = new Image();
      image.onerror = () => reject(new Error("فایل انتخاب‌شده تصویر معتبری نیست."));
      image.onload = () => {
        const side = Math.min(image.naturalWidth, image.naturalHeight);
        if (!side) {
          reject(new Error("ابعاد تصویر معتبر نیست."));
          return;
        }

        const canvas = document.createElement("canvas");
        canvas.width = 256;
        canvas.height = 256;
        const context = canvas.getContext("2d");
        if (!context) {
          reject(new Error("پردازش تصویر در این مرورگر ممکن نیست."));
          return;
        }

        context.drawImage(
          image,
          (image.naturalWidth - side) / 2,
          (image.naturalHeight - side) / 2,
          side,
          side,
          0,
          0,
          canvas.width,
          canvas.height,
        );

        for (const quality of [0.82, 0.7, 0.58, 0.46]) {
          const dataUrl = canvas.toDataURL("image/jpeg", quality);
          if (dataUrl.length <= MAX_AVATAR_DATA_URL_LENGTH) {
            resolve(dataUrl);
            return;
          }
        }
        reject(new Error("حجم تصویر پس از فشرده‌سازی همچنان بیش از حد مجاز است."));
      };
      image.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
}
