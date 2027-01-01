import { ATTACHMENT_CHIP_THUMB_CLASS } from './attachmentChipStyles'

export default function MediaChipThumbnail({ src, alt }: { src: string; alt: string }) {
  return <img src={src} alt={alt} className={ATTACHMENT_CHIP_THUMB_CLASS} />
}
