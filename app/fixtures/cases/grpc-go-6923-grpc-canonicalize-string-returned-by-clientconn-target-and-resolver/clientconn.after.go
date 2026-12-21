func (cc *ClientConn) Target() string {
	return cc.parsedTarget.String()
}

func (cc *ClientConn) parseTargetAndFindResolver() error {
	// [19 lines not shown]
	// always use passthrough scheme.
	defScheme := resolver.GetDefaultScheme()
	channelz.Infof(logger, cc.channelzID, "fallback to scheme %q", defScheme)
	canonicalTarget := defScheme + ":///" + cc.target
	parsedTarget, err = parseTarget(canonicalTarget)
	if err != nil {
		channelz.Infof(logger, cc.channelzID, "dial target %q parse failed: %v", canonicalTarget, err)
		return err
	}
	// [8 lines not shown]
}
