const (
	maxTriesPerEvent = 12
	finishTime       = 6 * time.Minute
	refreshTime      = 30 * time.Minute
	maxQueuedEvents  = 1000
	recordWorkers    = 8
)

func (e *eventBroadcasterImpl) recordToSink(ctx context.Context, event *eventsv1.Event, clock clock.Clock) {
	// Make a copy before modification, because there could be multiple listeners.
	eventCopy := event.DeepCopy()
	record := func() *eventsv1.Event {
		e.mu.Lock()
		defer e.mu.Unlock()
		eventKey := getKey(eventCopy)
		isomorphicEvent, isIsomorphic := e.eventCache[eventKey]
		if isIsomorphic {
			if isomorphicEvent.Series != nil {
				isomorphicEvent.Series.Count++
				isomorphicEvent.Series.LastObservedTime = metav1.MicroTime{Time: clock.Now()}
				return nil
			}
			isomorphicEvent.Series = &eventsv1.EventSeries{
				Count:            2,
				LastObservedTime: metav1.MicroTime{Time: clock.Now()},
			}
			// Make a copy of the Event to make sure that recording it
			// doesn't mess with the object stored in cache.
			return isomorphicEvent.DeepCopy()
		}
		e.eventCache[eventKey] = eventCopy
		// Make a copy of the Event to make sure that recording it doesn't
		// mess with the object stored in cache.
		return eventCopy.DeepCopy()
	}()
	if record != nil {
		select {
		case e.eventQueue <- record:
		default:
			klog.FromContext(ctx).Error(nil, "Unable to record event: too many queued events, dropped event", "event", record)
		}
	}
}

// recordingWorker delivers queued events to the sink until the context is
// canceled.
func (e *eventBroadcasterImpl) recordingWorker(ctx context.Context) {
	defer utilruntime.HandleCrash()
	for {
		select {
		case <-ctx.Done():
			return
		case record := <-e.eventQueue:
			// TODO: Add a metric counting the number of recording attempts
			e.attemptRecording(ctx, record)
		}
	}
}

func (e *eventBroadcasterImpl) startRecordingEvents(ctx context.Context) error {
	eventHandler := func(obj runtime.Object) {
		event, ok := obj.(*eventsv1.Event)
		if !ok {
			klog.FromContext(ctx).Error(nil, "unexpected type, expected eventsv1.Event")
			return
		}
		e.recordToSink(ctx, event, clock.RealClock{})
	}
	stopWatcher, err := e.StartEventWatcher(eventHandler)
	if err != nil {
		return err
	}
	for range recordWorkers {
		go e.recordingWorker(ctx)
	}
	go func() {
		<-ctx.Done()
		stopWatcher()
	}()
	return nil
}

// StartRecordingToSink starts sending events received from the specified eventBroadcaster to the given sink.
