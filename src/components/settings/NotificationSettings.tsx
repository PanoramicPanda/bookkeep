import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bell, Lock, Save, TestTube } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { settingsApi, type NotificationSettings as NotificationSettingsData } from '@/lib/api';

/** Admin settings for request notifications sent through an Apprise API server. */
export default function NotificationSettings() {
  const queryClient = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ['settings', 'notifications'],
    queryFn: settingsApi.getNotifications,
  });

  const [form, setForm] = useState({ apprise_url: '', on_new_request: false, public_url: '', tag: '', rich_embed: false });

  useEffect(() => {
    if (data) {
      setForm({
        apprise_url: data.apprise_url,
        on_new_request: data.on_new_request,
        public_url: data.public_url,
        tag: data.tag,
        rich_embed: data.rich_embed,
      });
    }
  }, [data]);

  const locked = (field: keyof NotificationSettingsData) => Boolean(data?.locked_fields.includes(field));

  const saveMutation = useMutation({
    mutationFn: () => {
      const update: Partial<typeof form> = {};
      (Object.keys(form) as (keyof typeof form)[]).forEach((field) => {
        if (!locked(field)) {
          (update as Record<string, unknown>)[field] = form[field];
        }
      });
      return settingsApi.updateNotifications(update);
    },
    onSuccess: (saved) => {
      queryClient.setQueryData(['settings', 'notifications'], saved);
      toast.success('Notification settings saved');
    },
    onError: (err: Error) => toast.error('Could not save notification settings', { description: err.message }),
  });

  const testMutation = useMutation({
    mutationFn: settingsApi.testNotification,
    onSuccess: () => toast.success('Test notification sent'),
    onError: (err: Error) => toast.error('Test notification failed', { description: err.message }),
  });

  const lockIcon = (field: keyof NotificationSettingsData) =>
    locked(field) ? <Lock className="inline h-3 w-3 ml-1 text-muted-foreground" aria-label="Set by environment variable" /> : null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bell className="h-5 w-5" />
          Notifications
        </CardTitle>
        <CardDescription>
          Send a notification through your Apprise API server when someone makes a request. Where it
          goes (Discord, ntfy, email...) is set up in Apprise.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-center justify-between">
          <Label htmlFor="notify-on-new-request">Notify on new requests {lockIcon('on_new_request')}</Label>
          <Switch
            id="notify-on-new-request"
            checked={form.on_new_request}
            disabled={isLoading || locked('on_new_request')}
            onCheckedChange={(checked) => setForm({ ...form, on_new_request: checked })}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="notify-apprise-url">Apprise URL {lockIcon('apprise_url')}</Label>
          <Input
            id="notify-apprise-url"
            placeholder="http://apprise:8000/notify/bookkeep"
            value={form.apprise_url}
            disabled={isLoading || locked('apprise_url')}
            onChange={(e) => setForm({ ...form, apprise_url: e.target.value })}
          />
          <p className="text-xs text-muted-foreground">
            A stateful Apprise API endpoint (<code>/notify/&lt;key&gt;</code>). Stored encrypted.
          </p>
        </div>
        <div className="flex items-center justify-between gap-4">
          <div className="space-y-1">
            <Label htmlFor="notify-rich-embed">Rich Discord embed {lockIcon('rich_embed')}</Label>
            <p className="text-xs text-muted-foreground">
              Adds the <code>[[label:]]</code>/<code>[[color:]]</code> markers and cover image used by the
              <code> discordembed://</code> Apprise plugin. Leave off for other Apprise targets.
            </p>
          </div>
          <Switch
            id="notify-rich-embed"
            checked={form.rich_embed}
            disabled={isLoading || locked('rich_embed')}
            onCheckedChange={(checked) => setForm({ ...form, rich_embed: checked })}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="notify-tag">Apprise tag (optional) {lockIcon('tag')}</Label>
          <Input
            id="notify-tag"
            placeholder="all"
            value={form.tag}
            disabled={isLoading || locked('tag')}
            onChange={(e) => setForm({ ...form, tag: e.target.value })}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="notify-public-url">Bookkeep public URL (optional) {lockIcon('public_url')}</Label>
          <Input
            id="notify-public-url"
            placeholder="https://requests.example.com"
            value={form.public_url}
            disabled={isLoading || locked('public_url')}
            onChange={(e) => setForm({ ...form, public_url: e.target.value })}
          />
          <p className="text-xs text-muted-foreground">Used to add a link to the book in each notification.</p>
        </div>
        <div className="flex gap-2 justify-end">
          <Button
            variant="outline"
            size="sm"
            disabled={testMutation.isPending || !data?.apprise_url}
            onClick={() => testMutation.mutate()}
            title={data?.apprise_url ? undefined : 'Save an Apprise URL first'}
          >
            <TestTube className="h-4 w-4 mr-2" />
            {testMutation.isPending ? 'Sending...' : 'Send test'}
          </Button>
          <Button size="sm" disabled={saveMutation.isPending || isLoading} onClick={() => saveMutation.mutate()}>
            <Save className="h-4 w-4 mr-2" />
            {saveMutation.isPending ? 'Saving...' : 'Save'}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
