declare module 'next' {
  export interface Metadata {
    title?: string | { default: string; template?: string }
    description?: string
    [key: string]: unknown
  }
}

declare module 'next/link' {
  import type { ComponentType, AnchorHTMLAttributes } from 'react'
  const Link: ComponentType<
    AnchorHTMLAttributes<HTMLAnchorElement> & {
      href: string
      prefetch?: boolean
      replace?: boolean
      scroll?: boolean
      shallow?: boolean
      passHref?: boolean
      legacyBehavior?: boolean
      locale?: string | false
    }
  >
  export default Link
}

declare module 'next/navigation' {
  export function useRouter(): {
    push: (href: string) => void
    replace: (href: string) => void
    back: () => void
    forward: () => void
    refresh: () => void
    prefetch: (href: string) => void
  }
  export function usePathname(): string
  export function useSearchParams(): ReadonlyURLSearchParams
  export function useParams(): Record<string, string | string[]>
  interface ReadonlyURLSearchParams extends Iterable<[string, string]> {
    get(name: string): string | null
    getAll(name: string): string[]
    has(name: string): boolean
    keys(): IterableIterator<string>
    values(): IterableIterator<string>
    entries(): IterableIterator<[string, string]>
    forEach(callback: (value: string, key: string) => void): void
    toString(): string
  }
}

declare module 'next/font/google' {
  import type { CSSProperties } from 'react'
  interface NextFont {
    className: string
    style: CSSProperties
  }
  export function Inter(options?: { subsets?: string[]; variable?: string; display?: string }): NextFont
  export function other(options?: unknown): NextFont
}

declare module 'next/dist/lib/metadata/types/metadata-interface.js' {
  export type ResolvingMetadata = (props: unknown) => Promise<unknown>
  export type ResolvingViewport = (props: unknown) => Promise<unknown>
}
