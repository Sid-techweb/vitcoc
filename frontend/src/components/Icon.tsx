import { useState } from "react";

/** Game art when we have it, otherwise a lettered tile (only some Town Hall 7 art ships with the app). */
export function Icon({ src, name, alt = "", ...rest }: { src?: string; name: string; alt?: string } & React.ImgHTMLAttributes<HTMLImageElement>) {
  const [bad, setBad] = useState(false);
  if (!src || bad)
    return (
      <span className="icon-fallback" role={alt ? "img" : undefined} aria-label={alt || undefined} aria-hidden={alt ? undefined : true}>
        {name.replace(/[^A-Za-z]/g, "").slice(0, 2)}
      </span>
    );
  return <img src={src} alt={alt} onError={() => setBad(true)} {...rest} />;
}
