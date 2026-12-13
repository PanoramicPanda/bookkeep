import type { Book } from '@/types/book';

export interface LibraryAvailability {
  ebook: boolean;
  audiobook: boolean;
}

/** The fields of a local library book (from /api/books) used for matching. */
export interface LibraryBookRecord {
  hardcover_id?: number | null;
  isbn?: string | null;
  title?: string | null;
  author?: string | null;
  ebook_available?: boolean | null;
  audiobook_available?: boolean | null;
}

function normalizeText(value?: string | null): string {
  return (value || '')
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

function normalizeIsbn(value?: string | null): string {
  return (value || '').replace(/[^0-9Xx]/g, '').toUpperCase();
}

function splitAuthors(value?: string | null): string[] {
  return (value || '')
    .split(/,|&|\band\b/gi)
    .map(normalizeText)
    .filter(Boolean);
}

function authorsOverlap(a?: string | null, b?: string | null): boolean {
  const left = splitAuthors(a);
  const right = splitAuthors(b);

  if (left.length === 0 || right.length === 0) {
    return false;
  }

  return left.some((author) => right.includes(author));
}

function matchesLibraryBook(book: Book, libraryBook: LibraryBookRecord): boolean {
  const hardcoverMatch =
    !!book.hardcoverId &&
    !!libraryBook.hardcover_id &&
    book.hardcoverId === libraryBook.hardcover_id;

  const bookIsbn = normalizeIsbn(book.isbn);
  const libraryIsbn = normalizeIsbn(libraryBook.isbn);
  const isbnMatch =
    !!bookIsbn &&
    !!libraryIsbn &&
    bookIsbn === libraryIsbn;

  const titleMatch =
    !!book.title &&
    !!libraryBook.title &&
    normalizeText(book.title) === normalizeText(libraryBook.title);

  const titleAuthorMatch =
    titleMatch &&
    authorsOverlap(book.author, libraryBook.author);

  return hardcoverMatch || isbnMatch || titleAuthorMatch;
}

export function getLibraryAvailability(
  book: Book,
  libraryBooks: LibraryBookRecord[],
): LibraryAvailability {
  const matches = libraryBooks.filter((libraryBook) =>
    matchesLibraryBook(book, libraryBook),
  );

  // The backend already reports availability (matched by Hardcover ID and
  // edition ISBNs). The client-side list is capped and only supplements it,
  // so never let it hide availability the server reported.
  return {
    ebook:
      Boolean(book.ebookAvailable) ||
      matches.some((item) => Boolean(item.ebook_available)),
    audiobook:
      Boolean(book.audiobookAvailable) ||
      matches.some((item) => Boolean(item.audiobook_available)),
  };
}
