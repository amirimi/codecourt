func (cc *ClientConn) Target() string {
	return cc.target
}

func (cc *ClientConn) parseTargetAndFindResolver() error {
	// [20 lines not shown]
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
