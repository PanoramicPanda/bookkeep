import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BookOpen, Headphones, Link2, Link2Off, Search, ShieldCheck } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { booksApi, type LocalBook } from '@/lib/api';

type FormatType = 'ebook' | 'audiobook';

interface AdminAvailabilityPanelProps {
  book: LocalBook;
  /** Query keys to refresh after a change (book record, request status...). */
  invalidateKeys: unknown[][];
}

const FORMAT_LABEL: Record<FormatType, string> = { ebook: 'eBook', audiobook: 'Audiobook' };

/**
 * Admin-only controls for when automatic matching gets it wrong: mark a format
 * available by hand, clear it, or link the book to a specific Audiobookshelf item.
 */
export function AdminAvailabilityPanel({ book, invalidateKeys }: AdminAvailabilityPanelProps) {
  const queryClient = useQueryClient();
  const [linkOpen, setLinkOpen] = useState(false);
  const [searchText, setSearchText] = useState(book.title);
  const [submittedQuery, setSubmittedQuery] = useState(book.title);

  const refresh = () => {
    invalidateKeys.forEach((queryKey) => queryClient.invalidateQueries({ queryKey }));
    queryClient.invalidateQueries({ queryKey: ['books', 'library-availability'] });
  };

  const markMutation = useMutation({
    mutationFn: ({ format, available }: { format: FormatType; available: boolean }) =>
      available ? booksApi.markAvailable(book.id, format) : booksApi.clearAvailability(book.id, format),
    onSuccess: (result, { format, available }) => {
      refresh();
      const closed = result.updated_requests ? ` and closed ${result.updated_requests} request(s)` : '';
      toast.success(
        available
          ? `${FORMAT_LABEL[format]} marked available${closed}`
          : `${FORMAT_LABEL[format]} availability cleared`,
      );
    },
    onError: (err: Error) => toast.error('Could not update availability', { description: err.message }),
  });

  const candidatesQuery = useQuery({
    queryKey: ['abs-candidates', book.id, submittedQuery],
    queryFn: () => booksApi.searchAudiobookshelf(book.id, submittedQuery),
    enabled: linkOpen && submittedQuery.trim().length > 0,
    staleTime: 30_000,
  });

  const linkMutation = useMutation({
    mutationFn: (itemId: string) => booksApi.linkAudiobookshelf(book.id, itemId),
    onSuccess: (result) => {
      refresh();
      setLinkOpen(false);
      const formats = [
        result.audiobook_available && 'audiobook',
        result.ebook_available && 'ebook',
      ].filter(Boolean).join(' + ');
      toast.success('Linked to Audiobookshelf', {
        description: `Marked available: ${formats || 'nothing (item has no audio or ebook)'}`
          + (result.unlinked_book_id ? '. The item was unlinked from another book.' : ''),
      });
    },
    onError: (err: Error) => toast.error('Could not link item', { description: err.message }),
  });

  const unlinkMutation = useMutation({
    mutationFn: () => booksApi.unlinkAudiobookshelf(book.id),
    onSuccess: () => {
      refresh();
      toast.success('Audiobookshelf link removed');
    },
    onError: (err: Error) => toast.error('Could not remove link', { description: err.message }),
  });

  const busy = markMutation.isPending || linkMutation.isPending || unlinkMutation.isPending;

  const formatRow = (format: FormatType) => {
    const available = format === 'ebook' ? book.ebook_available : book.audiobook_available;
    const manual = format === 'ebook' ? book.ebook_manually_available : book.audiobook_manually_available;
    const Icon = format === 'ebook' ? BookOpen : Headphones;
    return (
      <div key={format} className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-sm">
          <Icon className="h-4 w-4 text-muted-foreground" />
          <span className="font-medium">{FORMAT_LABEL[format]}</span>
          {available ? (
            <Badge variant="secondary">Available</Badge>
          ) : (
            <Badge variant="outline">Not available</Badge>
          )}
          {manual && <Badge variant="outline">Manual</Badge>}
        </div>
        {available ? (
          <Button
            size="sm"
            variant="ghost"
            disabled={busy}
            onClick={() => {
              if (window.confirm(`Clear ${FORMAT_LABEL[format]} availability for this book?`)) {
                markMutation.mutate({ format, available: false });
              }
            }}
          >
            Clear
          </Button>
        ) : (
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => markMutation.mutate({ format, available: true })}
          >
            Mark available
          </Button>
        )}
      </div>
    );
  };

  return (
    <div className="max-w-2xl rounded-xl border border-border/50 bg-card/50 p-4 space-y-3">
      <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
        <ShieldCheck className="h-4 w-4 text-primary" />
        Library status (admin)
      </div>
      {formatRow('ebook')}
      {formatRow('audiobook')}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-border/50">
        <div className="text-xs text-muted-foreground pt-2">
          {book.audiobookshelf_id
            ? <>Linked to Audiobookshelf item <code>{book.audiobookshelf_id}</code></>
            : 'Not linked to an Audiobookshelf item'}
        </div>
        <div className="flex gap-2 pt-2">
          {book.audiobookshelf_id && (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => unlinkMutation.mutate()}>
              <Link2Off className="h-4 w-4 mr-1" />
              Unlink
            </Button>
          )}
          <Button size="sm" variant="outline" disabled={busy} onClick={() => setLinkOpen(true)}>
            <Link2 className="h-4 w-4 mr-1" />
            {book.audiobookshelf_id ? 'Change link' : 'Link Audiobookshelf item'}
          </Button>
        </div>
      </div>

      <Dialog open={linkOpen} onOpenChange={setLinkOpen}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle>Link to Audiobookshelf</DialogTitle>
            <DialogDescription>
              Pick the Audiobookshelf item that is this book. Its formats are marked available and
              open requests for them are closed.
            </DialogDescription>
          </DialogHeader>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setSubmittedQuery(searchText.trim());
            }}
          >
            <Input value={searchText} onChange={(e) => setSearchText(e.target.value)} placeholder="Title or author" />
            <Button type="submit" variant="outline">
              <Search className="h-4 w-4" />
            </Button>
          </form>
          <div className="max-h-80 overflow-y-auto space-y-2">
            {candidatesQuery.isLoading && <p className="text-sm text-muted-foreground">Searching…</p>}
            {candidatesQuery.error && (
              <p className="text-sm text-destructive">{(candidatesQuery.error as Error).message}</p>
            )}
            {candidatesQuery.data?.items.length === 0 && (
              <p className="text-sm text-muted-foreground">No items found.</p>
            )}
            {candidatesQuery.data?.items.map((item) => {
              const isCurrent = item.id === book.audiobookshelf_id;
              return (
                <div key={item.id} className="flex items-start justify-between gap-3 rounded-lg border border-border/50 p-3">
                  <div className="min-w-0 space-y-1">
                    <div className="text-sm font-medium truncate">
                      {item.title}
                      {item.subtitle ? `: ${item.subtitle}` : ''}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {[item.author, item.published_year].filter(Boolean).join(' · ')}
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {item.has_audiobook && <Badge variant="secondary">Audiobook</Badge>}
                      {item.has_ebook && <Badge variant="secondary">eBook</Badge>}
                      {item.linked_book_id && !isCurrent && (
                        <Badge variant="outline">Linked to: {item.linked_book_title}</Badge>
                      )}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    disabled={busy || isCurrent}
                    onClick={() => linkMutation.mutate(item.id)}
                  >
                    {isCurrent ? 'Linked' : 'Link'}
                  </Button>
                </div>
              );
            })}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
