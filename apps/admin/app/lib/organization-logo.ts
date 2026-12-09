const MAX_LOGO_DATA_URL_LENGTH = 400_000;
const MAX_SOURCE_FILE_BYTES = 8 * 1024 * 1024;
const MAX_DIMENSIONS = [512, 384, 256, 192, 128];

export function toOrganizationLogoDataUrl(file: File): Promise<string> {
  if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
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
        if (!image.naturalWidth || !image.naturalHeight) {
          reject(new Error("ابعاد تصویر معتبر نیست."));
          return;
        }

        for (const maxDimension of MAX_DIMENSIONS) {
          const scale = Math.min(
            1,
            maxDimension / Math.max(image.naturalWidth, image.naturalHeight),
          );
          const canvas = document.createElement("canvas");
          canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
          canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
          const context = canvas.getContext("2d");
          if (!context) {
            reject(new Error("پردازش تصویر در این مرورگر ممکن نیست."));
            return;
          }

          context.drawImage(image, 0, 0, canvas.width, canvas.height);
          const dataUrl = canvas.toDataURL("image/webp", 0.82);
          if (dataUrl.length <= MAX_LOGO_DATA_URL_LENGTH) {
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
